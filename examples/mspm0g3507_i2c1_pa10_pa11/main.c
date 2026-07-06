#include "icm45686_mspm0.h"
#include "ti_msp_dl_config.h"
#include <stdint.h>

#if !defined(CPUCLK_FREQ_MHZ) && defined(CPUCLK_FREQ)
#define CPUCLK_FREQ_MHZ (CPUCLK_FREQ / 1000000u)
#endif

#define ICM45686_TEST_SAMPLE_PERIOD_MS (20u)
#define ICM45686_TEST_SAMPLE_PERIOD_S  (0.02f)

typedef struct {
    uint32_t sample_count;
    int last_status;
    uint8_t whoami;
    uint8_t ready;
    float ax_g;
    float ay_g;
    float az_g;
    float gx_dps;
    float gy_dps;
    float gz_dps;
    float temp_c;
    float pitch_deg;
    float roll_deg;
    float yaw_deg;
} icm45686_test_snapshot_t;

volatile uint32_t g_tick_ms = 0;
volatile icm45686_test_snapshot_t g_icm45686_test = {0};

static icm45686_mspm0_t s_imu;

void SysTick_Handler(void)
{
    g_tick_ms++;
}

static void delay_ms(uint32_t ms)
{
    uint32_t start = g_tick_ms;
    while ((g_tick_ms - start) < ms) {
        __WFI();
    }
}

static void uart_putc(char c)
{
    while (DL_UART_Main_isTXFIFOFull(UART_DEBUG_INST)) {
    }
    DL_UART_Main_transmitData(UART_DEBUG_INST, (uint8_t)c);
}

static void uart_write(const char *s)
{
    while (s && *s) {
        uart_putc(*s++);
    }
}

static void uart_write_u32(uint32_t v)
{
    char buf[10];
    uint32_t i = 0;

    if (v == 0u) {
        uart_putc('0');
        return;
    }

    while (v > 0u && i < sizeof(buf)) {
        buf[i++] = (char)('0' + (v % 10u));
        v /= 10u;
    }
    while (i > 0u) {
        uart_putc(buf[--i]);
    }
}

static void uart_write_i32(int32_t v)
{
    if (v < 0) {
        uart_putc('-');
        v = -v;
    }
    uart_write_u32((uint32_t)v);
}

static void uart_write_hex8(uint8_t v)
{
    static const char hex[] = "0123456789ABCDEF";
    uart_write("0x");
    uart_putc(hex[(v >> 4) & 0x0F]);
    uart_putc(hex[v & 0x0F]);
}

static void uart_write_scaled_100(float v)
{
    int32_t scaled;

    if (v < 0.0f) {
        uart_putc('-');
        v = -v;
    }

    scaled = (int32_t)(v * 100.0f + 0.5f);
    uart_write_u32((uint32_t)(scaled / 100));
    uart_putc('.');
    uint32_t frac = (uint32_t)(scaled % 100);
    uart_putc((char)('0' + (frac / 10u)));
    uart_putc((char)('0' + (frac % 10u)));
}

static void snapshot_update(int status)
{
    g_icm45686_test.last_status = status;
    g_icm45686_test.ready = ICM45686_MSPM0_IsReady(&s_imu);
    g_icm45686_test.ax_g = s_imu.ax_g;
    g_icm45686_test.ay_g = s_imu.ay_g;
    g_icm45686_test.az_g = s_imu.az_g;
    g_icm45686_test.gx_dps = s_imu.gx_dps;
    g_icm45686_test.gy_dps = s_imu.gy_dps;
    g_icm45686_test.gz_dps = s_imu.gz_dps;
    g_icm45686_test.temp_c = s_imu.temp_c;
    g_icm45686_test.pitch_deg = s_imu.pitch_deg;
    g_icm45686_test.roll_deg = s_imu.roll_deg;
    g_icm45686_test.yaw_deg = s_imu.yaw_deg;
}

static void print_snapshot(void)
{
    uart_write("n=");
    uart_write_u32(g_icm45686_test.sample_count);
    uart_write(" st=");
    uart_write_i32(g_icm45686_test.last_status);
    uart_write(" who=");
    uart_write_hex8(g_icm45686_test.whoami);
    uart_write(" A[g]=");
    uart_write_scaled_100(g_icm45686_test.ax_g);
    uart_putc(',');
    uart_write_scaled_100(g_icm45686_test.ay_g);
    uart_putc(',');
    uart_write_scaled_100(g_icm45686_test.az_g);
    uart_write(" G[dps]=");
    uart_write_scaled_100(g_icm45686_test.gx_dps);
    uart_putc(',');
    uart_write_scaled_100(g_icm45686_test.gy_dps);
    uart_putc(',');
    uart_write_scaled_100(g_icm45686_test.gz_dps);
    uart_write(" PRY=");
    uart_write_scaled_100(g_icm45686_test.pitch_deg);
    uart_putc(',');
    uart_write_scaled_100(g_icm45686_test.roll_deg);
    uart_putc(',');
    uart_write_scaled_100(g_icm45686_test.yaw_deg);
    uart_write(" T=");
    uart_write_scaled_100(g_icm45686_test.temp_c);
    uart_write("\r\n");
}

int main(void)
{
    int status;

    SYSCFG_DL_init();
    SysTick_Config(CPUCLK_FREQ_MHZ * 1000u);

    uart_write("\r\nICM45686 MSPM0G3507 I2C1 PA10/PA11 test\r\n");
    uart_write("Wiring: AD0=GND, CS=3V3, SDA=PA10, SCL=PA11, INT1=PA13 optional\r\n");
    uart_write("UART sample period: 20 ms\r\n");

    ICM45686_MSPM0_InitHandle(&s_imu, I2C_ICM_INST, ICM45686_MSPM0_DEFAULT_ADDR);
    ICM45686_MSPM0_SetFilter(&s_imu, ICM45686_TEST_SAMPLE_PERIOD_S, 0.98f);

    status = ICM45686_MSPM0_ReadWhoAmI(&s_imu, (uint8_t *)&g_icm45686_test.whoami);
    uart_write("WHO_AM_I=");
    uart_write_hex8(g_icm45686_test.whoami);
    uart_write(" expected=0xE9 status=");
    uart_write_i32(status);
    uart_write("\r\n");

    status = ICM45686_MSPM0_Begin(&s_imu);
    snapshot_update(status);
    if (status != INV_IMU_OK) {
        uart_write("ICM45686 init failed. Check wiring, 3V3 pull-ups, AD0=GND, CS=3V3.\r\n");
        while (1) {
            (void)ICM45686_MSPM0_ReadWhoAmI(&s_imu, (uint8_t *)&g_icm45686_test.whoami);
            snapshot_update(status);
            print_snapshot();
            delay_ms(500u);
        }
    }

    uart_write("ICM45686 init OK\r\n");

    while (1) {
        status = ICM45686_MSPM0_Update(&s_imu);
        if (status == INV_IMU_OK) {
            g_icm45686_test.sample_count++;
        }
        snapshot_update(status);
        print_snapshot();
        delay_ms(ICM45686_TEST_SAMPLE_PERIOD_MS);
    }
}
