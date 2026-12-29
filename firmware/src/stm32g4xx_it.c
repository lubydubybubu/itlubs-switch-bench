#include "stm32g4xx_hal.h"
#include "board.h"

extern PCD_HandleTypeDef hpcd_fs;

static void driver_off(void)
{
    GPIOB->BSRR = GPIO_PIN_11;   /* ~EN high: TMC2209 off (PIN_EN) */
}

void NMI_Handler(void) { driver_off(); for (;;) {} }
void HardFault_Handler(void) { driver_off(); for (;;) {} }
void MemManage_Handler(void) { driver_off(); for (;;) {} }
void BusFault_Handler(void) { driver_off(); for (;;) {} }
void UsageFault_Handler(void) { driver_off(); for (;;) {} }
void SVC_Handler(void) {}
void DebugMon_Handler(void) {}
void PendSV_Handler(void) {}
void SysTick_Handler(void) { HAL_IncTick(); }
void USB_LP_IRQHandler(void) { HAL_PCD_IRQHandler(&hpcd_fs); }
