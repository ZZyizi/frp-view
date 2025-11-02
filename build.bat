@echo off
chcp 65001
echo ======================================
echo FRP 管理工具打包脚本
echo ======================================
echo.

echo [1/4] 检查 Python 环境...
python --version
if errorlevel 1 (
    echo 错误: 未找到 Python，请先安装 Python 3.7+
    pause
    exit /b 1
)
echo.

echo [2/4] 安装依赖包...
pip install -r requirements.txt
if errorlevel 1 (
    echo 错误: 依赖安装失败
    pause
    exit /b 1
)
echo.

echo [3/4] 使用 PyInstaller 打包程序...
pyinstaller --noconfirm ^
    --onefile ^
    --windowed ^
    --name "FRP管理工具" ^
    --add-data "frp_0.61.1_windows_amd64;frp_0.61.1_windows_amd64" ^
    frp_manager.py

if errorlevel 1 (
    echo 错误: 打包失败
    pause
    exit /b 1
)
echo.

echo [4/4] 打包完成！
echo.
echo 生成的文件位置：
echo   dist\FRP管理工具.exe
echo.
echo 使用说明：
echo   1. 直接运行 FRP管理工具.exe，无需任何额外文件
echo   2. frpc.exe 已打包到程序中，首次运行会自动提取
echo   3. 首次运行会自动创建配置文件
echo   4. 程序图标已内嵌，无需额外文件
echo   5. （可选）如果需要外部配置，可放置 frp_0.61.1_windows_amd64 文件夹
echo.
pause

