# Upstream Driver

The TDK InvenSense files in `third_party/tdk_icm45686` were copied from:

<https://github.com/tdk-invn-oss/motion.arduino.ICM45686>

The MSPM0 adapter currently uses only the basic register-polling path. The
official Arduino wrapper also contains FIFO, APEX, auxiliary I2C, and eDMP
examples; those are intentionally not included in this first MSPM0 extraction.

Keep the original TDK license file at:

`third_party/tdk_icm45686/LICENSE`
