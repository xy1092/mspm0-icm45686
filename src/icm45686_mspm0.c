#include "icm45686_mspm0.h"
#include <math.h>
#include <stddef.h>
#include <string.h>
#include <ti/driverlib/m0p/dl_core.h>

#ifndef ICM45686_MSPM0_CPU_HZ
#ifdef CPUCLK_FREQ
#define ICM45686_MSPM0_CPU_HZ CPUCLK_FREQ
#else
#define ICM45686_MSPM0_CPU_HZ 32000000u
#endif
#endif

#define ICM45686_I2C_TX_FIFO_BYTES 8u
#define ICM45686_SPI_READ_BIT       0x80u
#define ICM45686_SPI_WRITE_MASK     0x7Fu
#define ICM45686_RAW_MAX           32768.0f
#define ICM45686_DEFAULT_WAIT      100000u

static void icm_sleep_us(uint32_t us)
{
    uint32_t cycles_per_us = ICM45686_MSPM0_CPU_HZ / 1000000u;
    if (cycles_per_us == 0u) {
        cycles_per_us = 1u;
    }

    while (us > 1000u) {
        delay_cycles(cycles_per_us * 1000u);
        us -= 1000u;
    }
    if (us > 0u) {
        delay_cycles(cycles_per_us * us);
    }
}

static int i2c_wait_idle(icm45686_mspm0_t *dev)
{
    uint32_t timeout = dev->wait_limit;
    uint32_t status;

    do {
        status = DL_I2C_getControllerStatus(dev->i2c);
        if ((status & DL_I2C_CONTROLLER_STATUS_ERROR) != 0u) {
            DL_I2C_resetControllerTransfer(dev->i2c);
            return -1;
        }
        if (timeout-- == 0u) {
            DL_I2C_resetControllerTransfer(dev->i2c);
            return -1;
        }
    } while ((status & DL_I2C_CONTROLLER_STATUS_IDLE) == 0u ||
             (status & (DL_I2C_CONTROLLER_STATUS_BUSY |
                        DL_I2C_CONTROLLER_STATUS_BUSY_BUS)) != 0u);

    return 0;
}

static void i2c_start_command_read(icm45686_mspm0_t *dev, uint16_t len)
{
    DL_Common_updateReg(&dev->i2c->MASTER.MSA,
        (((uint32_t)dev->address << I2C_MSA_SADDR_OFS) |
         (uint32_t)DL_I2C_CONTROLLER_DIRECTION_RX),
        (I2C_MSA_SADDR_MASK | I2C_MSA_DIR_MASK));

    DL_Common_updateReg(&dev->i2c->MASTER.MCTR,
        (((uint32_t)len << I2C_MCTR_MBLEN_OFS) |
         I2C_MCTR_BURSTRUN_ENABLE |
         I2C_MCTR_START_ENABLE |
         I2C_MCTR_RD_ON_TXEMPTY_ENABLE |
         I2C_MCTR_STOP_ENABLE),
        (I2C_MCTR_MBLEN_MASK |
         I2C_MCTR_BURSTRUN_MASK |
         I2C_MCTR_START_MASK |
         I2C_MCTR_RD_ON_TXEMPTY_MASK |
         I2C_MCTR_STOP_MASK));
}

static int i2c_write_packet(icm45686_mspm0_t *dev, const uint8_t *buf, uint32_t len)
{
    if (dev == NULL || dev->i2c == NULL || buf == NULL ||
        len == 0u || len > ICM45686_I2C_TX_FIFO_BYTES) {
        return -1;
    }

    DL_I2C_resetControllerTransfer(dev->i2c);
    if (DL_I2C_fillControllerTXFIFO(dev->i2c, buf, (uint16_t)len) !=
        (uint16_t)len) {
        DL_I2C_resetControllerTransfer(dev->i2c);
        return -1;
    }
    if (i2c_wait_idle(dev) != 0) {
        return -1;
    }

    DL_I2C_startControllerTransfer(dev->i2c, dev->address,
        DL_I2C_CONTROLLER_DIRECTION_TX, (uint16_t)len);
    delay_cycles(32u);

    return i2c_wait_idle(dev);
}

static int icm_i2c_write(void *context, uint8_t reg, const uint8_t *buf, uint32_t len)
{
    icm45686_mspm0_t *dev = (icm45686_mspm0_t *)context;
    uint8_t tx[ICM45686_I2C_TX_FIFO_BYTES];

    if (dev == NULL || buf == NULL || len > (ICM45686_I2C_TX_FIFO_BYTES - 1u)) {
        return -1;
    }

    tx[0] = reg;
    for (uint32_t i = 0; i < len; ++i) {
        tx[i + 1u] = buf[i];
    }

    return i2c_write_packet(dev, tx, len + 1u);
}

static int icm_i2c_read(void *context, uint8_t reg, uint8_t *buf, uint32_t len)
{
    icm45686_mspm0_t *dev = (icm45686_mspm0_t *)context;
    uint32_t timeout;
    uint32_t rx = 0u;

    if (dev == NULL || dev->i2c == NULL || buf == NULL ||
        len == 0u || len > 0x0FFFu) {
        return -1;
    }

    DL_I2C_resetControllerTransfer(dev->i2c);
    if (DL_I2C_fillControllerTXFIFO(dev->i2c, &reg, 1u) != 1u) {
        DL_I2C_resetControllerTransfer(dev->i2c);
        return -1;
    }
    if (i2c_wait_idle(dev) != 0) {
        return -1;
    }

    i2c_start_command_read(dev, (uint16_t)len);
    delay_cycles(32u);

    timeout = dev->wait_limit * (len + 1u);
    while (rx < len) {
        uint32_t status = DL_I2C_getControllerStatus(dev->i2c);
        if ((status & DL_I2C_CONTROLLER_STATUS_ERROR) != 0u) {
            DL_I2C_resetControllerTransfer(dev->i2c);
            return -1;
        }
        if (!DL_I2C_isControllerRXFIFOEmpty(dev->i2c)) {
            buf[rx++] = DL_I2C_receiveControllerData(dev->i2c);
            timeout = dev->wait_limit * (len - rx + 1u);
        } else if (timeout-- == 0u) {
            DL_I2C_resetControllerTransfer(dev->i2c);
            return -1;
        }
    }

    return i2c_wait_idle(dev);
}

static void spi_cs_low(icm45686_mspm0_t *dev)
{
    if (dev->cs_port != NULL && dev->cs_pin != 0u) {
        DL_GPIO_clearPins(dev->cs_port, dev->cs_pin);
        icm_sleep_us(2u);
    }
}

static void spi_cs_high(icm45686_mspm0_t *dev)
{
    if (dev->cs_port != NULL && dev->cs_pin != 0u) {
        DL_GPIO_setPins(dev->cs_port, dev->cs_pin);
        icm_sleep_us(2u);
    }
}

static int spi_wait_not_busy(icm45686_mspm0_t *dev)
{
    uint32_t timeout = dev->wait_limit;

    while (DL_SPI_isBusy(dev->spi)) {
        if (timeout-- == 0u) {
            return -1;
        }
    }

    return 0;
}

static void spi_drain_rx(icm45686_mspm0_t *dev)
{
    while (!DL_SPI_isRXFIFOEmpty(dev->spi)) {
        (void)DL_SPI_receiveData8(dev->spi);
    }
}

static int spi_transfer8(icm45686_mspm0_t *dev, uint8_t tx, uint8_t *rx)
{
    uint32_t timeout = dev->wait_limit;

    while (DL_SPI_isTXFIFOFull(dev->spi)) {
        if (timeout-- == 0u) {
            return -1;
        }
    }

    DL_SPI_transmitData8(dev->spi, tx);

    timeout = dev->wait_limit;
    while (DL_SPI_isRXFIFOEmpty(dev->spi)) {
        if (timeout-- == 0u) {
            return -1;
        }
    }

    if (rx != NULL) {
        *rx = DL_SPI_receiveData8(dev->spi);
    } else {
        (void)DL_SPI_receiveData8(dev->spi);
    }

    return 0;
}

static int icm_spi_write(void *context, uint8_t reg, const uint8_t *buf, uint32_t len)
{
    icm45686_mspm0_t *dev = (icm45686_mspm0_t *)context;

    if (dev == NULL || dev->spi == NULL || buf == NULL || len == 0u) {
        return -1;
    }

    if (spi_wait_not_busy(dev) != 0) {
        return -1;
    }
    spi_drain_rx(dev);
    spi_cs_low(dev);

    if (spi_transfer8(dev, (uint8_t)(reg & ICM45686_SPI_WRITE_MASK), NULL) != 0) {
        spi_cs_high(dev);
        return -1;
    }
    for (uint32_t i = 0; i < len; ++i) {
        if (spi_transfer8(dev, buf[i], NULL) != 0) {
            spi_cs_high(dev);
            return -1;
        }
    }

    if (spi_wait_not_busy(dev) != 0) {
        spi_cs_high(dev);
        return -1;
    }
    spi_cs_high(dev);
    return 0;
}

static int icm_spi_read(void *context, uint8_t reg, uint8_t *buf, uint32_t len)
{
    icm45686_mspm0_t *dev = (icm45686_mspm0_t *)context;

    if (dev == NULL || dev->spi == NULL || buf == NULL || len == 0u) {
        return -1;
    }

    if (spi_wait_not_busy(dev) != 0) {
        return -1;
    }
    spi_drain_rx(dev);
    spi_cs_low(dev);

    if (spi_transfer8(dev, (uint8_t)(reg | ICM45686_SPI_READ_BIT), NULL) != 0) {
        spi_cs_high(dev);
        return -1;
    }
    for (uint32_t i = 0; i < len; ++i) {
        if (spi_transfer8(dev, 0x00u, &buf[i]) != 0) {
            spi_cs_high(dev);
            return -1;
        }
    }

    if (spi_wait_not_busy(dev) != 0) {
        spi_cs_high(dev);
        return -1;
    }
    spi_cs_high(dev);
    return 0;
}

static void clear_measurements(icm45686_mspm0_t *dev)
{
    dev->ax_g = 0.0f;
    dev->ay_g = 0.0f;
    dev->az_g = 0.0f;
    dev->gx_dps = 0.0f;
    dev->gy_dps = 0.0f;
    dev->gz_dps = 0.0f;
    dev->temp_c = 0.0f;
    dev->pitch_deg = 0.0f;
    dev->roll_deg = 0.0f;
    dev->yaw_deg = 0.0f;
}

void ICM45686_MSPM0_InitHandle(icm45686_mspm0_t *dev,
                               I2C_Regs *i2c,
                               uint8_t address)
{
    if (dev == NULL) {
        return;
    }

    memset(dev, 0, sizeof(*dev));
    dev->i2c = i2c;
    dev->address = (address == 0u) ? ICM45686_MSPM0_DEFAULT_ADDR : address;
    dev->wait_limit = ICM45686_DEFAULT_WAIT;
    dev->accel_fsr_g = ICM45686_MSPM0_DEFAULT_ACCEL_FSR_G;
    dev->gyro_fsr_dps = ICM45686_MSPM0_DEFAULT_GYRO_FSR_DPS;
    dev->filter_dt_s = 1.0f / (float)ICM45686_MSPM0_DEFAULT_ODR_HZ;
    dev->filter_alpha = 0.98f;

    dev->tdk.transport.context = dev;
    dev->tdk.transport.read_reg = icm_i2c_read;
    dev->tdk.transport.write_reg = icm_i2c_write;
    dev->tdk.transport.serif_type = UI_I2C;
    dev->tdk.transport.sleep_us = icm_sleep_us;
}

void ICM45686_MSPM0_InitHandleSPI(icm45686_mspm0_t *dev,
                                  SPI_Regs *spi,
                                  GPIO_Regs *cs_port,
                                  uint32_t cs_pin)
{
    if (dev == NULL) {
        return;
    }

    memset(dev, 0, sizeof(*dev));
    dev->spi = spi;
    dev->cs_port = cs_port;
    dev->cs_pin = cs_pin;
    dev->wait_limit = ICM45686_DEFAULT_WAIT;
    dev->accel_fsr_g = ICM45686_MSPM0_DEFAULT_ACCEL_FSR_G;
    dev->gyro_fsr_dps = ICM45686_MSPM0_DEFAULT_GYRO_FSR_DPS;
    dev->filter_dt_s = 1.0f / (float)ICM45686_MSPM0_DEFAULT_ODR_HZ;
    dev->filter_alpha = 0.98f;

    spi_cs_high(dev);
    dev->tdk.transport.context = dev;
    dev->tdk.transport.read_reg = icm_spi_read;
    dev->tdk.transport.write_reg = icm_spi_write;
    dev->tdk.transport.serif_type = UI_SPI4;
    dev->tdk.transport.sleep_us = icm_sleep_us;
}

void ICM45686_MSPM0_SetFilter(icm45686_mspm0_t *dev, float dt_s, float alpha)
{
    if (dev == NULL) {
        return;
    }
    if (dt_s > 0.0f) {
        dev->filter_dt_s = dt_s;
    }
    if (alpha >= 0.0f && alpha <= 1.0f) {
        dev->filter_alpha = alpha;
    }
}

void ICM45686_MSPM0_SetGyroBias(icm45686_mspm0_t *dev,
                                float gx_bias_dps,
                                float gy_bias_dps,
                                float gz_bias_dps)
{
    if (dev == NULL) {
        return;
    }

    dev->gyro_bias_x_dps = gx_bias_dps;
    dev->gyro_bias_y_dps = gy_bias_dps;
    dev->gyro_bias_z_dps = gz_bias_dps;
}

int ICM45686_MSPM0_ReadWhoAmI(icm45686_mspm0_t *dev, uint8_t *whoami)
{
    if (dev == NULL) {
        return INV_IMU_ERROR_BAD_ARG;
    }
    return inv_imu_get_who_am_i(&dev->tdk, whoami);
}

int ICM45686_MSPM0_Begin(icm45686_mspm0_t *dev)
{
    int status = INV_IMU_OK;
    uint8_t who = 0u;

    if (dev == NULL || (dev->i2c == NULL && dev->spi == NULL)) {
        return INV_IMU_ERROR_BAD_ARG;
    }

    dev->ready = 0u;
    clear_measurements(dev);
    icm_sleep_us(3000u);

    if (dev->spi != NULL) {
        drive_config0_t drive_config0;

        drive_config0.pads_spi_slew = DRIVE_CONFIG0_PADS_SPI_SLEW_TYP_10NS;
        status |= inv_imu_write_reg(&dev->tdk, DRIVE_CONFIG0, 1, (uint8_t *)&drive_config0);
        if (status != INV_IMU_OK) {
            return status;
        }
        icm_sleep_us(2u);
    }

    status |= ICM45686_MSPM0_ReadWhoAmI(dev, &who);
    if (status != INV_IMU_OK || who != INV_IMU_WHOAMI) {
        return INV_IMU_ERROR;
    }

    status |= inv_imu_soft_reset(&dev->tdk);
    status |= inv_imu_set_accel_fsr(&dev->tdk, ACCEL_CONFIG0_ACCEL_UI_FS_SEL_16_G);
    status |= inv_imu_set_accel_frequency(&dev->tdk, ACCEL_CONFIG0_ACCEL_ODR_100_HZ);
    status |= inv_imu_set_gyro_fsr(&dev->tdk, GYRO_CONFIG0_GYRO_UI_FS_SEL_2000_DPS);
    status |= inv_imu_set_gyro_frequency(&dev->tdk, GYRO_CONFIG0_GYRO_ODR_100_HZ);
    status |= inv_imu_set_accel_mode(&dev->tdk, PWR_MGMT0_ACCEL_MODE_LN);
    status |= inv_imu_set_gyro_mode(&dev->tdk, PWR_MGMT0_GYRO_MODE_LN);
    if (status != INV_IMU_OK) {
        return status;
    }

    icm_sleep_us(GYR_STARTUP_TIME_US);
    dev->ready = 1u;
    return INV_IMU_OK;
}

int ICM45686_MSPM0_Update(icm45686_mspm0_t *dev)
{
    inv_imu_sensor_data_t raw;

    if (dev == NULL) {
        return INV_IMU_ERROR_BAD_ARG;
    }
    if (!dev->ready) {
        return INV_IMU_ERROR;
    }

    int status = inv_imu_get_register_data(&dev->tdk, &raw);
    if (status != INV_IMU_OK) {
        return status;
    }

    dev->ax_g = ((float)raw.accel_data[0] * dev->accel_fsr_g) / ICM45686_RAW_MAX;
    dev->ay_g = ((float)raw.accel_data[1] * dev->accel_fsr_g) / ICM45686_RAW_MAX;
    dev->az_g = ((float)raw.accel_data[2] * dev->accel_fsr_g) / ICM45686_RAW_MAX;
    dev->gx_dps = ((float)raw.gyro_data[0] * dev->gyro_fsr_dps) / ICM45686_RAW_MAX -
                  dev->gyro_bias_x_dps;
    dev->gy_dps = ((float)raw.gyro_data[1] * dev->gyro_fsr_dps) / ICM45686_RAW_MAX -
                  dev->gyro_bias_y_dps;
    dev->gz_dps = ((float)raw.gyro_data[2] * dev->gyro_fsr_dps) / ICM45686_RAW_MAX -
                  dev->gyro_bias_z_dps;
    dev->temp_c = 25.0f + ((float)raw.temp_data / 128.0f);

    float acc_pitch = atan2f(dev->ay_g, dev->az_g) * 57.2957795f;
    float acc_roll = atan2f(-dev->ax_g,
                            sqrtf(dev->ay_g * dev->ay_g +
                                  dev->az_g * dev->az_g)) * 57.2957795f;
    float alpha = dev->filter_alpha;

    dev->pitch_deg = alpha * (dev->pitch_deg + dev->gx_dps * dev->filter_dt_s) +
                     (1.0f - alpha) * acc_pitch;
    dev->roll_deg = alpha * (dev->roll_deg + dev->gy_dps * dev->filter_dt_s) +
                    (1.0f - alpha) * acc_roll;
    dev->yaw_deg += dev->gz_dps * dev->filter_dt_s;

    return INV_IMU_OK;
}

uint8_t ICM45686_MSPM0_IsReady(const icm45686_mspm0_t *dev)
{
    return (dev != NULL) ? dev->ready : 0u;
}
