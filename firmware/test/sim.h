/* Shared test helpers: assertions and a simulated Z stage. */
#pragma once
#include <stdio.h>
#include <stdlib.h>
#include "board.h"
#include "zaxis.h"

static int fails __attribute__((unused));
#define CHECK(c) do { if (!(c)) { fprintf(stderr, "%s:%d: CHECK(%s)\n", __FILE__, __LINE__, #c); fails++; } } while (0)
#define CHECK_EQ(a, b) do { long long _a = (a), _b = (b); if (_a != _b) { \
    fprintf(stderr, "%s:%d: %s = %lld, expected %lld\n", __FILE__, __LINE__, #a, _a, _b); fails++; } } while (0)
#define CHECK_NEAR(a, b, tol) do { long long _a = (a), _b = (b); if (llabs(_a - _b) > (tol)) { \
    fprintf(stderr, "%s:%d: %s = %lld, expected %lld +- %lld\n", __FILE__, __LINE__, #a, _a, _b, (long long)(tol)); fails++; } } while (0)
#define DONE() do { if (fails) { fprintf(stderr, "%s: %d failure(s)\n", __FILE__, fails); return 1; } \
    printf("%s: ok\n", __FILE__); return 0; } while (0)

/* Carriage: each ustep moves gain_ppm/1e6 x 312.5 nm (a lossy or slipping drive); stalled = no
 * movement.  The AS5311 reads the carriage, quantised to 1953.125 nm. */
typedef struct {
    double pos_nm;
    double gain;
    int stalled;
} stage_t;

static inline void stage_step(stage_t *s, int st)
{
    if (st && !s->stalled) s->pos_nm += st * 312.5 * s->gain;
}
static inline int32_t stage_enc(const stage_t *s)
{
    double c = s->pos_nm / 1953.125;
    long n = (long)(c < 0 ? c - 0.5 : c + 0.5);
    return (int32_t)(n * 15625 / 8);
}
