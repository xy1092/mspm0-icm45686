#ifndef ICM45686_MSPM0_H
#define ICM45686_MSPM0_H

#include <stdint.h>
#include <ti/driverlib/dl_gpio.h>
#include <ti/driverlib/dl_i2c.h>
#include <ti/driverlib/dl_spi.h>
#include "imu/inv_imu_driver.h"

#ifdef __cplusplus
extern "C" {
#endif

#define ICM45686_MSPM0_DEFAULT_ADDR        0x68u
#define ICM45686_MSPM0_DEFAULT_ACCEL_FSR_G 16.0f
#define ICM45686_MSPM0_DEFAULT_GYRO_FSR_DPS 2000.0f
#define ICM45686_MSPM0_DEFAULT_ODR_HZ      100u

typedef struct {
    I2C_Regs *i2c;
    SPI_Regs *spi;
    GPIO_Regs *cs_port;
    uint32_t cs_pin;
    uint8_t address;
    uint8_t ready;
    uint32_t wait_limit;

    inv_imu_device_t tdk;

    float accel_fsr_g;
    float gyro_fsr_dps;
    float gyro_bias_x_dps;
    float gyro_bias_y_dps;
    float gyro_bias_z_dps;
    float filter_dt_s;
    float filter_alpha;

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
} icm45686_mspm0_t;

void ICM45686_MSPM0_InitHandle(icm45686_mspm0_t *dev,
                               I2C_Regs *i2c,
                               uint8_t address);
void ICM45686_MSPM0_InitHandleSPI(icm45686_mspm0_t *dev,
                                  SPI_Regs *spi,
                                  GPIO_Regs *cs_port,
                                  uint32_t cs_pin);
void ICM45686_MSPM0_SetFilter(icm45686_mspm0_t *dev, float dt_s, float alpha);
void ICM45686_MSPM0_SetGyroBias(icm45686_mspm0_t *dev,
                                float gx_bias_dps,
                                float gy_bias_dps,
                                float gz_bias_dps);
int ICM45686_MSPM0_Begin(icm45686_mspm0_t *dev);
int ICM45686_MSPM0_ReadWhoAmI(icm45686_mspm0_t *dev, uint8_t *whoami);
int ICM45686_MSPM0_Update(icm45686_mspm0_t *dev);
uint8_t ICM45686_MSPM0_IsReady(const icm45686_mspm0_t *dev);

#ifdef __cplusplus
}
#endif

#endif
