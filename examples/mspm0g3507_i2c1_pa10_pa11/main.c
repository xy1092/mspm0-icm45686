#include "icm45686_mspm0.h"
#include "ti_msp_dl_config.h"
#include <stdint.h>

#if !defined(CPUCLK_FREQ_MHZ) && defined(CPUCLK_FREQ)
#define CPUCLK_FREQ_MHZ (CPUCLK_FREQ / 1000000u)
#endif

#define ICM45686_TEST_SAMPLE_PERIOD_MS (20u)
#define ICM45686_TEST_SAMPLE_PERIOD_S  (0.02f)
#define ICM45686_SPI_RUN_SCR_2MHZ      (7u)
#define ICM45686_SPI_OFFICIAL_MODE     (3u)
#define ICM45686_GYRO_BIAS_X_DPS       (-0.05940f)
#define ICM45686_GYRO_BIAS_Y_DPS       (-0.15117f)
#define ICM45686_GYRO_BIAS_Z_DPS       (-0.01979f)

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

static void spi_set_mode(uint32_t mode)
{
    DL_SPI_FRAME_FORMAT frame_format = DL_SPI_FRAME_FORMAT_MOTO3_POL0_PHA0;

    switch (mode) {
    case 0u:
        frame_format = DL_SPI_FRAME_FORMAT_MOTO3_POL0_PHA0;
        break;
    case 1u:
        frame_format = DL_SPI_FRAME_FORMAT_MOTO3_POL0_PHA1;
        break;
    case 2u:
        frame_format = DL_SPI_FRAME_FORMAT_MOTO3_POL1_PHA0;
        break;
    case 3u:
        frame_format = DL_SPI_FRAME_FORMAT_MOTO3_POL1_PHA1;
        break;
    default:
        break;
    }

    while (DL_SPI_isBusy(SPI_ICM_INST)) {
    }
    DL_SPI_disable(SPI_ICM_INST);
    DL_SPI_setFrameFormat(SPI_ICM_INST, frame_format);
    DL_SPI_setBitRateSerialClockDivider(SPI_ICM_INST, ICM45686_SPI_RUN_SCR_2MHZ);
    DL_SPI_enable(SPI_ICM_INST);
}

static int spi_raw_read8(uint8_t reg, uint8_t *value)
{
    if (value == 0) {
        return -1;
    }
    return s_imu.tdk.transport.read_reg(s_imu.tdk.transport.context, reg, value, 1u);
}

static void print_spi_raw_scan(const char *tag)
{
    static const uint8_t regs[] = {
        0x00u, /* ACCEL_DATA_X1_UI */
        0x01u, /* ACCEL_DATA_X0_UI */
        0x10u, /* PWR_MGMT0 */
        0x2Cu, /* INTF_CONFIG0 */
        0x2Du, /* INTF_CONFIG1_OVRD */
        0x72u, /* WHO_AM_I */
    };

    uart_write("SPI raw scan ");
    uart_write(tag);
    uart_write(":");
    for (uint32_t i = 0u; i < (sizeof(regs) / sizeof(regs[0])); ++i) {
        uint8_t value = 0u;
        int status = spi_raw_read8(regs[i], &value);

        uart_putc(' ');
        uart_write_hex8(regs[i]);
        uart_putc('=');
        uart_write_hex8(value);
        uart_putc('/');
        uart_write_i32(status);
    }
    uart_write("\r\n");
}

static void configure_spi_mode(void)
{
    spi_set_mode(ICM45686_SPI_OFFICIAL_MODE);
    uart_write("SPI selected mode=3 speed=2MHz\r\n");
}

int main(void)
{
    int status;

    SYSCFG_DL_init();
    SysTick_Config(CPUCLK_FREQ_MHZ * 1000u);

    uart_write("\r\nICM45686 MSPM0G3507 SPI1 PB7/PB8/PB9/PB6 test\r\n");
    uart_write("Wiring: MISO=PB7, MOSI=PB8, SCLK=PB9, CS=PB6, INT1=PA13 optional\r\n");
    uart_write("UART loop delay: 20 ms\r\n");
    uart_write("Attitude dt: measured from SysTick\r\n");
    uart_write("SPI: official mode3, 2 MHz, manual CS on PB6\r\n");
    uart_write("Gyro bias calibration dps: ");
    uart_write_scaled_100(ICM45686_GYRO_BIAS_X_DPS);
    uart_putc(',');
    uart_write_scaled_100(ICM45686_GYRO_BIAS_Y_DPS);
    uart_putc(',');
    uart_write_scaled_100(ICM45686_GYRO_BIAS_Z_DPS);
    uart_write("\r\n");

    ICM45686_MSPM0_InitHandleSPI(&s_imu,
                                  SPI_ICM_INST,
                                  GPIO_ICM_PORT,
                                  GPIO_ICM_ICM_CS_PIN);
    ICM45686_MSPM0_SetFilter(&s_imu, ICM45686_TEST_SAMPLE_PERIOD_S, 0.98f);
    ICM45686_MSPM0_SetGyroBias(&s_imu,
                               ICM45686_GYRO_BIAS_X_DPS,
                               ICM45686_GYRO_BIAS_Y_DPS,
                               ICM45686_GYRO_BIAS_Z_DPS);

    configure_spi_mode();
    print_spi_raw_scan("before_begin");

    status = ICM45686_MSPM0_ReadWhoAmI(&s_imu, (uint8_t *)&g_icm45686_test.whoami);
    uart_write("WHO_AM_I=");
    uart_write_hex8(g_icm45686_test.whoami);
    uart_write(" expected=0xE9 status=");
    uart_write_i32(status);
    uart_write("\r\n");

    status = ICM45686_MSPM0_Begin(&s_imu);
    snapshot_update(status);
    if (status != INV_IMU_OK) {
        uint32_t fail_scan_count = 0u;

        uart_write("ICM45686 init failed. Check SPI wiring: MISO=PB7, MOSI=PB8, SCLK=PB9, CS=PB6.\r\n");
        while (1) {
            (void)ICM45686_MSPM0_ReadWhoAmI(&s_imu, (uint8_t *)&g_icm45686_test.whoami);
            snapshot_update(status);
            print_snapshot();
            if ((fail_scan_count++ % 4u) == 0u) {
                print_spi_raw_scan("retry");
            }
            delay_ms(500u);
        }
    }

    uart_write("ICM45686 init OK\r\n");

    uint32_t last_update_ms = g_tick_ms;
    while (1) {
        uint32_t now_ms = g_tick_ms;
        uint32_t dt_ms = now_ms - last_update_ms;
        last_update_ms = now_ms;
        if (dt_ms > 0u && dt_ms < 250u) {
            ICM45686_MSPM0_SetFilter(&s_imu, (float)dt_ms * 0.001f, 0.98f);
        } else {
            ICM45686_MSPM0_SetFilter(&s_imu, ICM45686_TEST_SAMPLE_PERIOD_S, 0.98f);
        }

        status = ICM45686_MSPM0_Update(&s_imu);
        if (status == INV_IMU_OK) {
            g_icm45686_test.sample_count++;
        }
        snapshot_update(status);
        print_snapshot();
        delay_ms(ICM45686_TEST_SAMPLE_PERIOD_MS);
    }
}
