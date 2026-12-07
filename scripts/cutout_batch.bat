@echo off
chcp 65001 >nul
setlocal enabledelayedexpansion

set "INPUT_DIR=E:\剪辑\素材\真寻\create"

for %%f in ("%INPUT_DIR%\*_cleaned.mp4") do (
    echo ======================================
    echo 正在处理: %%~nxf
    echo ======================================
    python cutout_water_video.py cutout "%%f" --model isnet-anime --format png_sequence
)

echo.
echo 全部处理完成！
pause
