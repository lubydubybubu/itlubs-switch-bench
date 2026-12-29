/* switch-bench main board firmware, target glue (STM32G474RET6, 24 MHz HSE, 150 MHz).
 *
 *   TIM2  32-bit free-running 1 MHz time base; CH1 captures ADS1220 DRDY (PA15)
 *   TIM3  AS5311 A/B quadrature (PC6/PC7), extended to 32 bit at 1 kHz
 *   TIM6  50 kHz step tick: zaxis_tick() -> DIR/STEP (priority 1)
 *   TIM7  1 kHz sample tick: latch TIM2 and TIM3, start the U1 ADC conversion (priority 2);
 *         the main loop finishes the sample and runs app_tick_1ms()
 *   ADC1  U1 HALL_OUT (PA0, IN1), 16x oversampling, ratiometric (VREF+ = +3V3A)
 *   SPI1  ADS1220 (PA5/6/7, CS PB4), 1000 SPS continuous
 *   USART3 TMC2209 single-wire UART (PB10, half duplex): GCONF / current / microsteps at start
 *   USB   FS CDC, line protocol (firmware/README.md)
 *   IWDG  ~100 ms
 *
 * Not yet in this skeleton (firmware/README.md): AS5311 SSI (SPI2), TMAG5273 (I2C3 + INT capture),
 * card EEPROM, socket NTC (ADC2), TRIG / MARK.  Their sensors_t fields report "absent". */
#include <string.h>
#include "stm32g4xx_hal.h"
#include "usbd_core.h"
#include "usbd_cdc.h"
#include "usbd_desc.h"
#include "cdc_if.h"
#include "board.h"
#include "app.h"
#include "lcell.h"
#include "tmc2209.h"

USBD_HandleTypeDef usbd;
static TIM_HandleTypeDef htim2, htim3, htim6, htim7;
static ADC_HandleTypeDef hadc1;
static SPI_HandleTypeDef hspi1;
static UART_HandleTypeDef huart3;
static IWDG_HandleTypeDef hiwdg;
static app_t app;

/* 1 kHz snapshot, written by the TIM7 ISR, consumed by the main loop */
static volatile uint32_t tick_pending;
static volatile uint32_t snap_t_us;
static volatile uint16_t snap_enc16;
static int32_t enc_ext;          /* extended A/B count */
static uint16_t enc_last;

/* ADS1220 */
static bool lc_ok;
static lcell_t lcell;            /* last result, capture time, age, error / overrun counts */

/* command lines from the USB interrupt: a small queue of complete lines */
static linebuf_t rx_lb;
static char rx_q[4][PROTO_LINE_MAX];
static volatile uint8_t rx_head, rx_tail;

void cmd_rx_byte(uint8_t c)
{
    if (linebuf_put(&rx_lb, (char)c)) {
        if ((uint8_t)(rx_head - rx_tail) < 4) {
            memcpy(rx_q[rx_head % 4], rx_lb.buf, PROTO_LINE_MAX);
            rx_head++;
        }
    }
}

/* stream lines (S / F / M) are bulk: they are refused first when the ring fills, so replies,
 * FAULT and terminal lines still get through; the app counts refusals (lost= in DONE PRESS) */
static int out_line(void *ctx, const char *line)
{
    (void)ctx;
    bool bulk = (line[0] == 'S' || line[0] == 'F' || line[0] == 'M') && line[1] == ' ';
    return cdc_line(line, bulk);
}

void Error_Handler(void)
{
    HAL_GPIO_WritePin(PIN_EN, GPIO_PIN_SET);   /* driver off */
    __disable_irq();
    for (;;) {
    }
}

static void clock_config(void)
{
    RCC_OscInitTypeDef o = {0};
    RCC_ClkInitTypeDef c = {0};
    RCC_PeriphCLKInitTypeDef p = {0};
    HAL_PWREx_ControlVoltageScaling(PWR_REGULATOR_VOLTAGE_SCALE1);
    o.OscillatorType = RCC_OSCILLATORTYPE_HSE | RCC_OSCILLATORTYPE_HSI48 | RCC_OSCILLATORTYPE_LSI;
    o.HSEState = RCC_HSE_ON;
    o.HSI48State = RCC_HSI48_ON;
    o.LSIState = RCC_LSI_ON;
    o.PLL.PLLState = RCC_PLL_ON;
    o.PLL.PLLSource = RCC_PLLSOURCE_HSE;
    o.PLL.PLLM = RCC_PLLM_DIV6;          /* 24 / 6 = 4 MHz */
    o.PLL.PLLN = 75;                     /* 300 MHz VCO */
    o.PLL.PLLR = RCC_PLLR_DIV2;          /* 150 MHz SYSCLK (range 1, no boost) */
    o.PLL.PLLP = RCC_PLLP_DIV2;
    o.PLL.PLLQ = RCC_PLLQ_DIV2;
    if (HAL_RCC_OscConfig(&o) != HAL_OK) Error_Handler();
    c.ClockType = RCC_CLOCKTYPE_HCLK | RCC_CLOCKTYPE_SYSCLK | RCC_CLOCKTYPE_PCLK1 | RCC_CLOCKTYPE_PCLK2;
    c.SYSCLKSource = RCC_SYSCLKSOURCE_PLLCLK;
    c.AHBCLKDivider = RCC_SYSCLK_DIV1;
    c.APB1CLKDivider = RCC_HCLK_DIV1;
    c.APB2CLKDivider = RCC_HCLK_DIV1;
    if (HAL_RCC_ClockConfig(&c, FLASH_LATENCY_4) != HAL_OK) Error_Handler();
    p.PeriphClockSelection = RCC_PERIPHCLK_USB | RCC_PERIPHCLK_ADC12 | RCC_PERIPHCLK_USART3;
    p.UsbClockSelection = RCC_USBCLKSOURCE_HSI48;
    p.Adc12ClockSelection = RCC_ADC12CLKSOURCE_SYSCLK;
    p.Usart3ClockSelection = RCC_USART3CLKSOURCE_PCLK1;
    if (HAL_RCCEx_PeriphCLKConfig(&p) != HAL_OK) Error_Handler();
    /* HSI48 trimmed to the host's SOF */
    __HAL_RCC_CRS_CLK_ENABLE();
    RCC_CRSInitTypeDef crs = {0};
    crs.Prescaler = RCC_CRS_SYNC_DIV1;
    crs.Source = RCC_CRS_SYNC_SOURCE_USB;
    crs.Polarity = RCC_CRS_SYNC_POLARITY_RISING;
    crs.ReloadValue = __HAL_RCC_CRS_RELOADVALUE_CALCULATE(48000000, 1000);
    crs.ErrorLimitValue = 34;
    crs.HSI48CalibrationValue = 32;
    HAL_RCCEx_CRSConfig(&crs);
}

static void pin(GPIO_TypeDef *port, uint32_t p, uint32_t mode, uint32_t pull, uint32_t af)
{
    GPIO_InitTypeDef g = {0};
    g.Pin = p;
    g.Mode = mode;
    g.Pull = pull;
    g.Speed = GPIO_SPEED_FREQ_HIGH;
    g.Alternate = af;
    HAL_GPIO_Init(port, &g);
}

static void gpio_init(void)
{
    __HAL_RCC_GPIOA_CLK_ENABLE();
    __HAL_RCC_GPIOB_CLK_ENABLE();
    __HAL_RCC_GPIOC_CLK_ENABLE();
    __HAL_RCC_GPIOF_CLK_ENABLE();
    HAL_GPIO_WritePin(PIN_EN, GPIO_PIN_SET);        /* driver off until the app allows it */
    HAL_GPIO_WritePin(PIN_ADS_CS, GPIO_PIN_SET);
    HAL_GPIO_WritePin(PIN_SSI_CS, GPIO_PIN_SET);
    HAL_GPIO_WritePin(PIN_STEP, GPIO_PIN_RESET);
    pin(PIN_EN, GPIO_MODE_OUTPUT_PP, GPIO_NOPULL, 0);
    pin(PIN_STEP, GPIO_MODE_OUTPUT_PP, GPIO_NOPULL, 0);
    pin(PIN_DIR, GPIO_MODE_OUTPUT_PP, GPIO_NOPULL, 0);
    pin(PIN_ADS_CS, GPIO_MODE_OUTPUT_PP, GPIO_NOPULL, 0);
    pin(PIN_SSI_CS, GPIO_MODE_OUTPUT_PP, GPIO_NOPULL, 0);
    pin(PIN_LED, GPIO_MODE_OUTPUT_PP, GPIO_NOPULL, 0);
    pin(PIN_TRIG, GPIO_MODE_OUTPUT_PP, GPIO_NOPULL, 0);
    pin(PIN_LIM_UP, GPIO_MODE_INPUT, GPIO_PULLUP, 0);
    pin(PIN_LIM_DN, GPIO_MODE_INPUT, GPIO_PULLUP, 0);
    pin(PIN_EN_SENSE, GPIO_MODE_INPUT, GPIO_NOPULL, 0);
    pin(PIN_TMC_DIAG, GPIO_MODE_INPUT, GPIO_PULLDOWN, 0);
    pin(PIN_ENC_I, GPIO_MODE_INPUT, GPIO_NOPULL, 0);
    pin(PIN_U2_INT, GPIO_MODE_INPUT, GPIO_PULLUP, 0);
    pin(PIN_HALL, GPIO_MODE_ANALOG, GPIO_NOPULL, 0);
    pin(PIN_NTC, GPIO_MODE_ANALOG, GPIO_NOPULL, 0);
    pin(PIN_ENC_A, GPIO_MODE_AF_PP, GPIO_PULLUP, GPIO_AF2_TIM3);
    pin(PIN_ENC_B, GPIO_MODE_AF_PP, GPIO_PULLUP, GPIO_AF2_TIM3);
    pin(PIN_ADS_DRDY, GPIO_MODE_AF_PP, GPIO_PULLUP, GPIO_AF1_TIM2);
    pin(GPIOA, GPIO_PIN_5 | GPIO_PIN_6 | GPIO_PIN_7, GPIO_MODE_AF_PP, GPIO_NOPULL, GPIO_AF5_SPI1);
    pin(PIN_TMC_UART, GPIO_MODE_AF_OD, GPIO_PULLUP, GPIO_AF7_USART3);
}

static void timers_init(void)
{
    __HAL_RCC_TIM2_CLK_ENABLE();
    __HAL_RCC_TIM3_CLK_ENABLE();
    __HAL_RCC_TIM6_CLK_ENABLE();
    __HAL_RCC_TIM7_CLK_ENABLE();
    /* TIM2: 1 MHz, 32 bit, CH1 input capture on DRDY falling edge */
    htim2.Instance = TIM2;
    htim2.Init.Prescaler = 150 - 1;
    htim2.Init.Period = 0xFFFFFFFFu;
    htim2.Init.CounterMode = TIM_COUNTERMODE_UP;
    if (HAL_TIM_IC_Init(&htim2) != HAL_OK) Error_Handler();
    TIM_IC_InitTypeDef ic = {TIM_ICPOLARITY_FALLING, TIM_ICSELECTION_DIRECTTI, TIM_ICPSC_DIV1, 0};
    HAL_TIM_IC_ConfigChannel(&htim2, &ic, TIM_CHANNEL_1);
    HAL_TIM_IC_Start(&htim2, TIM_CHANNEL_1);
    /* TIM3: quadrature x4 */
    htim3.Instance = TIM3;
    htim3.Init.Period = 0xFFFF;
    TIM_Encoder_InitTypeDef e = {0};
    e.EncoderMode = TIM_ENCODERMODE_TI12;
    e.IC1Polarity = TIM_ICPOLARITY_RISING;
    e.IC1Selection = TIM_ICSELECTION_DIRECTTI;
    e.IC1Filter = 4;
    e.IC2Polarity = TIM_ICPOLARITY_RISING;
    e.IC2Selection = TIM_ICSELECTION_DIRECTTI;
    e.IC2Filter = 4;
    if (HAL_TIM_Encoder_Init(&htim3, &e) != HAL_OK) Error_Handler();
    HAL_TIM_Encoder_Start(&htim3, TIM_CHANNEL_ALL);
    /* TIM6: 50 kHz step tick */
    htim6.Instance = TIM6;
    htim6.Init.Prescaler = 0;
    htim6.Init.Period = 150000000u / (1000000u / ZAXIS_TICK_US) - 1;
    if (HAL_TIM_Base_Init(&htim6) != HAL_OK) Error_Handler();
    /* TIM7: 1 kHz sample tick */
    htim7.Instance = TIM7;
    htim7.Init.Prescaler = 150 - 1;
    htim7.Init.Period = 1000 - 1;
    if (HAL_TIM_Base_Init(&htim7) != HAL_OK) Error_Handler();
    HAL_NVIC_SetPriority(TIM6_DAC_IRQn, 1, 0);
    HAL_NVIC_SetPriority(TIM7_DAC_IRQn, 2, 0);
    HAL_NVIC_EnableIRQ(TIM6_DAC_IRQn);
    HAL_NVIC_EnableIRQ(TIM7_DAC_IRQn);
}

static void adc_init(void)
{
    __HAL_RCC_ADC12_CLK_ENABLE();
    hadc1.Instance = ADC1;
    hadc1.Init.ClockPrescaler = ADC_CLOCK_SYNC_PCLK_DIV4;
    hadc1.Init.Resolution = ADC_RESOLUTION_12B;
    hadc1.Init.DataAlign = ADC_DATAALIGN_RIGHT;
    hadc1.Init.ScanConvMode = ADC_SCAN_DISABLE;
    hadc1.Init.EOCSelection = ADC_EOC_SINGLE_CONV;
    hadc1.Init.ContinuousConvMode = DISABLE;
    hadc1.Init.NbrOfConversion = 1;
    hadc1.Init.ExternalTrigConv = ADC_SOFTWARE_START;
    hadc1.Init.Overrun = ADC_OVR_DATA_OVERWRITTEN;
    hadc1.Init.OversamplingMode = ENABLE;
    hadc1.Init.Oversampling.Ratio = ADC_OVERSAMPLING_RATIO_16;
    hadc1.Init.Oversampling.RightBitShift = ADC_RIGHTBITSHIFT_4;
    hadc1.Init.Oversampling.TriggeredMode = ADC_TRIGGEREDMODE_SINGLE_TRIGGER;
    hadc1.Init.Oversampling.OversamplingStopReset = ADC_REGOVERSAMPLING_CONTINUED_MODE;
    if (HAL_ADC_Init(&hadc1) != HAL_OK) Error_Handler();
    ADC_ChannelConfTypeDef ch = {0};
    ch.Channel = ADC_CHANNEL_1;
    ch.Rank = ADC_REGULAR_RANK_1;
    ch.SamplingTime = ADC_SAMPLETIME_47CYCLES_5;
    ch.SingleDiff = ADC_SINGLE_ENDED;
    ch.OffsetNumber = ADC_OFFSET_NONE;
    if (HAL_ADC_ConfigChannel(&hadc1, &ch) != HAL_OK) Error_Handler();
    HAL_ADCEx_Calibration_Start(&hadc1, ADC_SINGLE_ENDED);
}

/* ------------------------------------------------------------ ADS1220 (SPI mode 1) */
static bool ads_xfer(const uint8_t *tx, uint8_t *rx, uint16_t n)
{
    HAL_GPIO_WritePin(PIN_ADS_CS, GPIO_PIN_RESET);
    HAL_StatusTypeDef st = HAL_SPI_TransmitReceive(&hspi1, (uint8_t *)tx, rx, n, 2);
    HAL_GPIO_WritePin(PIN_ADS_CS, GPIO_PIN_SET);
    return st == HAL_OK;
}

static void ads_init(void)
{
    __HAL_RCC_SPI1_CLK_ENABLE();
    hspi1.Instance = SPI1;
    hspi1.Init.Mode = SPI_MODE_MASTER;
    hspi1.Init.Direction = SPI_DIRECTION_2LINES;
    hspi1.Init.DataSize = SPI_DATASIZE_8BIT;
    hspi1.Init.CLKPolarity = SPI_POLARITY_LOW;
    hspi1.Init.CLKPhase = SPI_PHASE_2EDGE;
    hspi1.Init.NSS = SPI_NSS_SOFT;
    hspi1.Init.BaudRatePrescaler = SPI_BAUDRATEPRESCALER_64;   /* 2.3 MHz */
    hspi1.Init.FirstBit = SPI_FIRSTBIT_MSB;
    if (HAL_SPI_Init(&hspi1) != HAL_OK) Error_Handler();
    uint8_t rx[5];
    const uint8_t reset = 0x06;
    ads_xfer(&reset, rx, 1);
    HAL_Delay(1);
    /* WREG 0..3: AIN1/AIN2, gain 128, PGA on | 1000 SPS normal, continuous | REFP0/REFN0 | DRDY pin only */
    const uint8_t wreg[5] = {0x43, 0x3E, 0xC4, 0x40, 0x00};
    ads_xfer(wreg, rx, 5);
    const uint8_t rreg[5] = {0x23, 0, 0, 0, 0};
    lc_ok = ads_xfer(rreg, rx, 5) && rx[1] == 0x3E && rx[2] == 0xC4 && rx[3] == 0x40;
    const uint8_t start = 0x08;
    lc_ok = lc_ok && ads_xfer(&start, rx, 1);
    /* no result yet: lcell_age() reports stale until the first good conversion */
}

/* register / SPI accessors for lcell_poll() (the sequence itself is host tested) */
static bool ads_pending(bool *overrun)
{
    uint32_t sr = TIM2->SR;
    if (!lc_ok || !(sr & TIM_SR_CC1IF)) return false;
    *overrun = (sr & TIM_SR_CC1OF) != 0;            /* a DRDY was captured over an unread one */
    if (*overrun) TIM2->SR = ~TIM_SR_CC1OF;         /* rc_w0 */
    return true;
}
static uint32_t ads_capture(void) { return TIM2->CCR1; }   /* reading CCR1 clears CC1IF */
static bool ads_read(uint8_t r[3])
{
    static const uint8_t z[3] = {0, 0, 0};
    return ads_xfer(z, r, 3);
}
static uint32_t tim2_now(void) { return TIM2->CNT; }
static const lcell_hw_t ads_hw = {ads_pending, ads_capture, ads_read, tim2_now};

/* ------------------------------------------------------------ TMC2209 */
static void tmc_init(void)
{
    __HAL_RCC_USART3_CLK_ENABLE();
    huart3.Instance = USART3;
    huart3.Init.BaudRate = TMC_UART_BAUD;
    huart3.Init.WordLength = UART_WORDLENGTH_8B;
    huart3.Init.StopBits = UART_STOPBITS_1;
    huart3.Init.Parity = UART_PARITY_NONE;
    huart3.Init.Mode = UART_MODE_TX_RX;
    huart3.Init.OverSampling = UART_OVERSAMPLING_16;
    if (HAL_HalfDuplex_Init(&huart3) != HAL_OK) Error_Handler();
    const struct { uint8_t reg; uint32_t val; } w[] = {
        {TMC_REG_GCONF, TMC_GCONF}, {TMC_REG_IHOLD_IRUN, TMC_IHOLD_IRUN}, {TMC_REG_CHOPCONF, TMC_CHOPCONF}};
    for (unsigned i = 0; i < sizeof w / sizeof w[0]; i++) {
        uint8_t d[8];
        tmc_write_datagram(d, 0, w[i].reg, w[i].val);
        HAL_HalfDuplex_EnableTransmitter(&huart3);
        HAL_UART_Transmit(&huart3, d, sizeof d, 5);
        HAL_Delay(2);
    }
    HAL_HalfDuplex_EnableReceiver(&huart3);
}

static void iwdg_init(void)
{
    hiwdg.Instance = IWDG;
    hiwdg.Init.Prescaler = IWDG_PRESCALER_32;   /* 32 kHz / 32 = 1 kHz */
    hiwdg.Init.Window = IWDG_WINDOW_DISABLE;
    hiwdg.Init.Reload = 100;
    if (HAL_IWDG_Init(&hiwdg) != HAL_OK) Error_Handler();
}

/* ------------------------------------------------------------ interrupts */
void TIM6_DAC_IRQHandler(void)
{
    TIM6->SR = ~TIM_SR_UIF;
    int s = zaxis_tick(&app.z);
    if (s) {
        HAL_GPIO_WritePin(PIN_DIR, s > 0 ? GPIO_PIN_SET : GPIO_PIN_RESET);   /* + = up */
        for (volatile int i = 0; i < 4; i++) {
        }                                                                     /* DIR setup >= 20 ns */
        HAL_GPIO_WritePin(PIN_STEP, GPIO_PIN_SET);
        for (volatile int i = 0; i < 20; i++) {
        }                                                                     /* STEP high >= 100 ns */
        HAL_GPIO_WritePin(PIN_STEP, GPIO_PIN_RESET);
    }
}

void TIM7_DAC_IRQHandler(void)
{
    TIM7->SR = ~TIM_SR_UIF;
    snap_t_us = TIM2->CNT;
    snap_enc16 = (uint16_t)TIM3->CNT;
    HAL_ADC_Start(&hadc1);
    tick_pending++;
}

/* ------------------------------------------------------------ sample + main loop */
static void sample(sensors_t *s)
{
    memset(s, 0, sizeof *s);
    s->t_us = snap_t_us;
    uint16_t e = snap_enc16;
    enc_ext += (int16_t)(e - enc_last);
    enc_last = e;
    s->enc_nm = (int32_t)((int64_t)enc_ext * ENC_NM_PER_COUNT_X8 / 8);
    if (HAL_ADC_PollForConversion(&hadc1, 1) == HAL_OK) s->hall = (uint16_t)HAL_ADC_GetValue(&hadc1);
    s->lc_present = lc_ok;
    /* the age is taken against TIM2 read after the poll: the capture may be later than the tick
     * snapshot (s->t_us), and snapshot - capture would underflow to ~4295 s */
    s->lc_new = lcell_poll(&lcell, &ads_hw);
    s->lc_raw = lcell.raw;
    s->lc_t_us = lcell.last_us;
    s->lc_err = lcell.err;
    s->lc_missed = lcell.missed;
    s->lc_age_us = lcell.age_us;
    s->estop_open = HAL_GPIO_ReadPin(PIN_EN) == GPIO_PIN_RESET && HAL_GPIO_ReadPin(PIN_EN_SENSE) == GPIO_PIN_SET;
    s->lim_up = HAL_GPIO_ReadPin(PIN_LIM_UP) == LIMIT_ACTIVE_LEVEL;
    s->lim_dn = HAL_GPIO_ReadPin(PIN_LIM_DN) == LIMIT_ACTIVE_LEVEL;
    /* not in the skeleton yet: SSI, U2, card EEPROM (sensors_t zeroed = absent) */
}

int main(void)
{
    HAL_Init();
    clock_config();
    gpio_init();
    timers_init();
    adc_init();
    ads_init();
    tmc_init();
    USBD_Init(&usbd, &FS_Desc, DEVICE_FS);
    USBD_RegisterClass(&usbd, &USBD_CDC);
    USBD_CDC_RegisterInterface(&usbd, &cdc_fops);
    USBD_Start(&usbd);

    sensors_t s;
    snap_t_us = TIM2->CNT;
    sample(&s);
    app_init(&app, &s, out_line, NULL);
    iwdg_init();
    HAL_TIM_Base_Start_IT(&htim6);
    HAL_TIM_Base_Start_IT(&htim7);

    /* app_line / app_tick_1ms change app.z, which the step tick reads: they run with the step
     * tick masked (a masked tick is skipped, which only slows the profile by 20 us; the encoder
     * loop and the move time limits see the real motion).  tech-debt: a lock-free hand-over. */
    uint32_t done = 0;
    for (;;) {
        while (rx_tail != rx_head) {
            HAL_NVIC_DisableIRQ(TIM6_DAC_IRQn);
            app_line(&app, rx_q[rx_tail % 4]);
            HAL_NVIC_EnableIRQ(TIM6_DAC_IRQn);
            rx_tail++;
        }
        if (tick_pending != done) {
            done++;
            sample(&s);
            HAL_NVIC_DisableIRQ(TIM6_DAC_IRQn);
            app_tick_1ms(&app, &s);
            HAL_NVIC_EnableIRQ(TIM6_DAC_IRQn);
            /* the e-stop loop is in series with this output: closing ~EN here cannot override it */
            HAL_GPIO_WritePin(PIN_EN, app_driver_on(&app) ? GPIO_PIN_RESET : GPIO_PIN_SET);
            HAL_GPIO_WritePin(PIN_LED, app.st == ST_FAULT ? GPIO_PIN_SET : GPIO_PIN_RESET);
            HAL_IWDG_Refresh(&hiwdg);
        }
        cdc_poll();
    }
}
