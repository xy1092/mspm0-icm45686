# IMU 小车上车调试计划

这份文档给后续“车修好以后”使用。当前分支已经先放好了可选的
Mahony 四元数姿态解算、加速度信任窗口、静止检测、陀螺仪零偏自动学习、
样本低通滤波和离线回放工具。没有车时不要把参数当成最终值，真正的优化
要靠上车日志来定。

适用对象以本仓库的 ICM45686 驱动为准。如果实际焊的是 ICM45688，先核对
WHO_AM_I、寄存器配置、ODR、FSR 和量程换算是否兼容，再复用这里的调参流程。

## 目标

- 先确认硬件读数稳定、坐标轴方向正确、采样周期准确。
- 再量化电机、轮胎、底盘对 IMU 的振动影响。
- 最后通过机械减振、低通滤波、加速度信任窗口、静止零偏学习和姿态算法
  对比，找到小车控制能接受的参数。
- 每次只改一个主要变量，保留 CSV 日志，避免凭感觉反复调。

## 当前代码状态

- 默认仍是互补滤波姿态解算，不会强制切到 Mahony。
- Mahony 6 轴四元数解算是可选模式，不依赖磁力计，所以 yaw 仍会随陀螺仪
  零偏慢慢漂移。
- 样本低通滤波、加速度信任窗口、静止检测和零偏自动学习都是可选功能。
- `tools/gyro_capture.py` 用于串口采集和静态/动态摘要。
- `tools/imu_replay.py` 用于把保存的日志离线回放到互补滤波和 Mahony 滤波，
  适合先在电脑上试参数。

## 上车前检查

1. 机械安装
   - IMU 板要硬固定，避免悬空飞线带来的弹性摆动。
   - 尽量远离电机、齿轮箱和会猛烈振动的结构件。
   - 如果必须靠近振源，优先处理机械问题：加固支架、缩短线、软硬适中的
     减振垫。不要一开始就用很低的软件滤波掩盖所有问题。
   - 标记传感器 X/Y/Z 方向，和小车前进方向、左/右转方向对应起来。

2. 电气和通信
   - 上电先只读 WHO_AM_I，确认返回值和当前芯片一致。
   - I2C/SPI 线尽量短，电源旁边加去耦电容，SDA/SCL 使用 3.3 V 上拉。
   - 电机启动时观察是否有通信错误、明显丢样或串口日志中断。

3. 固件基础
   - 实际更新周期必须和 `ICM45686_MSPM0_SetFilter()` 的 `dt_s` 一致。
     如果控制循环是 5 ms，就用 `0.005f`；如果是 10 ms，就用 `0.010f`。
   - 先开日志，不要马上闭环控制方向。
   - 日志里至少保留：时间戳、原始/滤波后 accel、gyro、pitch、roll、yaw、
     quaternion、stationary 标志、gyro bias、accel norm 和温度。

## 第一轮建议参数

这些参数是“能上车先跑起来采数据”的保守起点，不是最终值。假设 IMU 更新
频率是 100 Hz：

```c
ICM45686_MSPM0_SetFilter(&s_imu, 0.010f, 0.98f);
ICM45686_MSPM0_SetSampleLowPass(&s_imu, 15.0f, 30.0f);
ICM45686_MSPM0_SetAccelTrustWindow(&s_imu, 0.25f);
ICM45686_MSPM0_SetStationaryDetection(&s_imu, 1.5f, 0.08f, 50u);
ICM45686_MSPM0_SetGyroBiasAutoUpdate(&s_imu, 1u, 0.005f);
```

如果要对比 Mahony：

```c
ICM45686_MSPM0_SetAttitudeMode(&s_imu, ICM45686_MSPM0_ATTITUDE_MAHONY_6AXIS);
ICM45686_MSPM0_SetMahonyGains(&s_imu, 2.0f, 0.0f);
```

注意：

- 车强烈加减速时，accel norm 会偏离 1 g，此时加速度不再适合修正姿态。
  `SetAccelTrustWindow()` 的作用就是在这类时刻少信加速度。
- `hold_samples = 50` 在 100 Hz 下约等于 0.5 s，能降低振动时误判静止的概率。
- 开启零偏自动学习后，必须确认静止检测可靠，否则小车运动时会把真实角速度
  学进 bias，导致姿态更差。

## 上车测试顺序

1. 静止桌面测试
   - 车不上电机或电机断电，静止采 120 s。
   - 看 gyro bias、gyro RMS、yaw 漂移、accel norm 是否接近 1 g。

2. 上车静止测试
   - IMU 固定到车上，车轮离地，电机不转，采 120 s。
   - 和桌面测试对比，判断安装以后是否引入额外噪声。

3. 电机空转测试
   - 车轮离地，低速、中速、高速分别采 30 到 60 s。
   - 重点看 gyro RMS、accel norm 峰峰值、stationary 是否误触发。
   - 如果电机一转 gyro/accel 明显变差，先处理机械固定和电源噪声。

4. 地面直线测试
   - 低速直线 2 到 3 m，先不开姿态闭环修正。
   - 看加减速时 accel norm 超出 1 g 的幅度，用来定 accel trust window。

5. 地面转向测试
   - 低速固定 PWM 左转/右转，采 30 到 60 s。
   - 看 yaw 变化是否跟实际转向一致，确认轴方向和符号。

6. 回放调参
   - 先用保存的 CSV 离线调参数，确认结果更好后再写回固件。
   - 每组参数保留 replay CSV，方便比较。

7. 闭环小步验证
   - 先低速、短距离、低控制增益。
   - 如果出现延迟明显、转向过冲或静止误学习，回到日志分析，不要盲目提高
     控制增益。

## 推荐采集命令

静止采集：

```bash
python3 tools/gyro_capture.py --port /dev/ttyACM0 --mode static --duration 120
```

动态采集：

```bash
python3 tools/gyro_capture.py --port /dev/ttyACM0 --mode dynamic --duration 60
```

分析已有串口日志：

```bash
python3 tools/gyro_capture.py --input uart.log --mode dynamic --assume-period 0.02
```

离线回放一组保守参数：

```bash
python3 tools/imu_replay.py \
  --input captures/gyro_dynamic_YYYYMMDD_HHMMSS.csv \
  --accel-lpf 15 \
  --gyro-lpf 30 \
  --accel-window 0.25 \
  --stationary-gyro 1.5 \
  --stationary-accel 0.08 \
  --stationary-hold 50 \
  --bias-auto \
  --bias-learn 0.005
```

对比更强低通：

```bash
python3 tools/imu_replay.py \
  --input captures/gyro_dynamic_YYYYMMDD_HHMMSS.csv \
  --accel-lpf 8 \
  --gyro-lpf 20 \
  --accel-window 0.30 \
  --stationary-hold 50 \
  --bias-auto \
  --bias-learn 0.005
```

## 振动处理方案

小车跑动时振动通常不能只靠算法解决，建议按这个顺序处理：

1. 先机械
   - 检查 IMU 板是否松动、线束是否拉扯板子。
   - 检查轮胎偏心、轮毂松动、齿轮啮合、电机座松动。
   - 尝试薄泡棉、硅胶垫或橡胶柱，但不要太软。太软会让 IMU 变成低频摆锤，
     反而让姿态更慢、更漂。

2. 再采样和滤波
   - 保持固定采样周期，优先让 `dt_s` 准确。
   - gyro 低通先从 30 Hz 开始，振动严重再试 20 Hz。
   - accel 低通先从 15 Hz 开始，振动严重再试 8 到 12 Hz。
   - 如果低通以后控制明显变迟钝，说明滤波太重或控制环需要重新调。

3. 再限制加速度修正
   - 直线加速、刹车、压线颠簸时，accel norm 常常不是 1 g。
   - `accel-window` 可以先试 0.25 g；如果加速度经常被拒绝导致 pitch/roll
     漂得快，放宽到 0.30 g；如果振动时姿态被拉歪，收紧到 0.15 到 0.20 g。

4. 最后考虑频域优化
   - 如果日志里能看出固定振动频率，再考虑 notch filter。
   - 没测出频率前不要先写死 notch，因为不同地面、轮速、电机 PWM 都会改变
     频率。

## 调参判断标准

- 静止 120 s 的 yaw 漂移越小越好，但 6 轴 IMU 没有磁力计时不能期望 yaw
  完全不漂。
- gyro RMS 明显降低，同时转向响应没有变慢太多，说明低通比较合适。
- accel norm 多数时间接近 1 g，强加减速时允许短暂超出。
- stationary 只能在真正静止时触发，行驶中触发就是危险信号。
- bias 学习曲线应缓慢稳定，不应在运动段快速跳变。
- 同一份日志里，互补滤波和 Mahony 哪个更平稳、延迟更小、漂移更可控，就
  先用哪个。不要因为 Mahony 名字更高级就默认更适合当前小车。

## 后续可加功能

- 可配置 ODR/FSR：把 100 Hz、16 g、2000 dps 做成 API 参数。
- 提高采样率：如果控制需要，可以测试 200 Hz 或 400 Hz，但要同步调整 `dt_s`
  和串口日志负载。
- FIFO/DRDY：用 INT1 数据就绪或 FIFO 减少轮询抖动，改善 `dt_s` 稳定性。
- 硬件 DLPF：如果当前芯片寄存器支持，优先使用芯片内部滤波减轻 MCU 负担。
- 轴映射 API：把传感器安装方向和车体坐标变换显式配置，避免在控制代码里
  到处改符号。
- 振动指标输出：在 UART 中增加 gyro RMS、accel norm 峰值、stationary_count，
  方便现场判断。
- 参数持久化：调好的 bias、滤波截止频率、Mahony 参数可以保存到 flash。
- 故障保护：通信失败、dt 超限、accel norm 长时间异常时，控制层应降级或停机。

## 建议记录表

每次测试都记录这些信息：

```text
日期/场地:
固件 commit:
IMU 安装位置:
减振材料:
电池电压:
电机 PWM:
采样频率:
accel_lpf / gyro_lpf:
accel_window:
stationary 参数:
Mahony kp / ki:
现象:
CSV 文件:
结论:
```

