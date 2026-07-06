#include "bsp_imu.h"
#include "icm45686_mspm0.h"
#include "ti_msp_dl_config.h"

#ifndef ICM45686_I2C_INST
#define ICM45686_I2C_INST I2C_INST_INST
#endif

#ifndef ICM45686_I2C_ADDR
#define ICM45686_I2C_ADDR ICM45686_MSPM0_DEFAULT_ADDR
#endif

static icm45686_mspm0_t s_imu;

void BSP_IMU_Init(void)
{
    ICM45686_MSPM0_InitHandle(&s_imu, ICM45686_I2C_INST, ICM45686_I2C_ADDR);
    ICM45686_MSPM0_SetFilter(&s_imu, 0.005f, 0.98f);
    (void)ICM45686_MSPM0_Begin(&s_imu);
}

void BSP_IMU_Update(float *pitch, float *roll, float *yaw)
{
    if (ICM45686_MSPM0_Update(&s_imu) != INV_IMU_OK) {
        return;
    }
    if (pitch) *pitch = s_imu.pitch_deg;
    if (roll) *roll = s_imu.roll_deg;
    if (yaw) *yaw = s_imu.yaw_deg;
}

void BSP_IMU_GetGyro(float *gx, float *gy, float *gz)
{
    if (gx) *gx = s_imu.gx_dps;
    if (gy) *gy = s_imu.gy_dps;
    if (gz) *gz = s_imu.gz_dps;
}

void BSP_IMU_GetAccel(float *ax, float *ay, float *az)
{
    if (ax) *ax = s_imu.ax_g;
    if (ay) *ay = s_imu.ay_g;
    if (az) *az = s_imu.az_g;
}

uint8_t BSP_IMU_IsReady(void)
{
    return ICM45686_MSPM0_IsReady(&s_imu);
}

uint8_t BSP_IMU_ReadWhoAmI(uint8_t *whoami)
{
    return (ICM45686_MSPM0_ReadWhoAmI(&s_imu, whoami) == INV_IMU_OK) ? 1u : 0u;
}
