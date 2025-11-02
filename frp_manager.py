#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
FRP 可视化管理工具
支持配置编辑、启动停止、日志查看
"""

import tkinter as tk
from tkinter import ttk, scrolledtext, messagebox
import subprocess
import threading
import os
import sys
from pathlib import Path
import toml
from datetime import datetime
import pystray
from PIL import Image, ImageDraw
from io import BytesIO
import tempfile


def create_app_icon():
    """创建应用程序图标（嵌入式，不需要外部文件）"""
    # 创建64x64的图标
    size = 64
    image = Image.new('RGBA', (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    
    # 绘制渐变蓝色背景
    for i in range(size):
        alpha = int(255 * (1 - i / size * 0.3))
        color = (52, 152, 219, alpha)
        draw.rectangle([0, i, size, i+1], fill=color)
    
    # 绘制圆角矩形边框
    border_color = (41, 128, 185, 255)
    border_width = 3
    margin = 8
    
    # 外边框
    draw.rounded_rectangle(
        [margin, margin, size-margin, size-margin],
        radius=8,
        outline=border_color,
        width=border_width
    )
    
    # 绘制FRP文字
    try:
        # 简单的FRP字母绘制
        text_color = (255, 255, 255, 255)
        
        # F
        draw.line([18, 20, 18, 44], fill=text_color, width=3)
        draw.line([18, 20, 28, 20], fill=text_color, width=3)
        draw.line([18, 30, 26, 30], fill=text_color, width=3)
        
        # R
        draw.line([32, 20, 32, 44], fill=text_color, width=3)
        draw.line([32, 20, 40, 20], fill=text_color, width=3)
        draw.line([40, 20, 40, 30], fill=text_color, width=3)
        draw.line([32, 30, 40, 30], fill=text_color, width=3)
        draw.line([35, 30, 40, 44], fill=text_color, width=3)
        
        # P
        draw.line([44, 20, 44, 44], fill=text_color, width=3)
        draw.line([44, 20, 52, 20], fill=text_color, width=3)
        draw.line([52, 20, 52, 30], fill=text_color, width=3)
        draw.line([44, 30, 52, 30], fill=text_color, width=3)
        
    except Exception as e:
        print(f"绘制文字失败: {e}")
    
    return image


def create_icon_file():
    """创建临时图标文件用于窗口图标"""
    icon_image = create_app_icon()
    
    # 创建临时ico文件
    temp_dir = tempfile.gettempdir()
    icon_path = Path(temp_dir) / "frp_manager_icon.ico"
    
    try:
        # 保存为ico格式
        icon_image.save(str(icon_path), format='ICO', sizes=[(64, 64), (32, 32), (16, 16)])
        return icon_path
    except Exception as e:
        print(f"创建图标文件失败: {e}")
        return None


class FrpcManager:
    def __init__(self, root):
        self.root = root
        self.root.title("FRP 客户端管理工具")
        self.root.geometry("920x720")
        
        # 获取基础路径（用于查找资源文件）
        if getattr(sys, 'frozen', False):
            # 打包后的程序
            self.app_path = Path(sys.executable).parent
            # PyInstaller打包的资源在sys._MEIPASS
            if hasattr(sys, '_MEIPASS'):
                self.meipass_path = Path(sys._MEIPASS)
            else:
                self.meipass_path = None
            
            # 尝试从打包资源中获取frpc.exe
            self.frpc_exe = self.get_bundled_frpc_exe()
            if not self.frpc_exe or not self.frpc_exe.exists():
                # 如果找不到，尝试从外部目录
                self.base_path = self.app_path / "frp_0.61.1_windows_amd64"
                self.frpc_exe = self.base_path / "frpc.exe"
            else:
                # 如果从打包资源提取，使用临时目录的父目录作为工作目录
                self.base_path = self.frpc_exe.parent
        else:
            # 开发环境
            self.app_path = Path(__file__).parent
            self.base_path = self.app_path / "frp_0.61.1_windows_amd64"
            self.frpc_exe = self.base_path / "frpc.exe"
            self.meipass_path = None
        
        # 设置窗口图标（使用嵌入式图标）
        try:
            icon_path = create_icon_file()
            if icon_path and icon_path.exists():
                self.root.iconbitmap(str(icon_path))
            else:
                print("使用嵌入式图标")
        except Exception as e:
            print(f"设置窗口图标失败: {e}")
        
        # 配置文件保存到用户目录
        self.user_config_dir = Path.home() / "AppData" / "Local" / "FRPManager"
        self.config_file = self.user_config_dir / "frpc.toml"
        
        # 进程管理
        self.process = None
        self.is_running = False
        self.log_thread = None
        self.stop_log_thread = False
        
        # 配置数据
        self.config = {}
        
        # 程序设置配置文件也保存到用户目录
        self.settings_file = self.user_config_dir / "settings.toml"
        self.settings = self.load_settings()
        
        # 托盘相关
        self.tray_icon = None
        self.tray_thread = None
        
        # 保存frpc.exe提取信息（用于界面创建后记录日志）
        self.frpc_extraction_info = None
        
        # 创建界面
        self.create_widgets()
        
        # 如果frpc.exe是从打包资源提取的，记录日志
        if self.frpc_extraction_info:
            self.log_message(self.frpc_extraction_info)
        
        # 加载配置
        self.load_config()
        
        # 设置窗口关闭协议
        self.root.protocol("WM_DELETE_WINDOW", self.on_closing)
        
        # 根据设置决定是否创建系统托盘
        if self.settings.get('enable_tray', True):
            self.create_tray_icon()
    
    def get_bundled_frpc_exe(self):
        """获取打包的frpc.exe文件"""
        if not self.meipass_path:
            return None
        
        # 在打包资源中查找frpc.exe
        possible_paths = [
            self.meipass_path / "frpc.exe",
            self.meipass_path / "frp_0.61.1_windows_amd64" / "frpc.exe",
        ]
        
        for path in possible_paths:
            if path.exists():
                # 打包后的资源可能是只读的，需要复制到可写位置
                temp_dir = Path(tempfile.gettempdir()) / "FRPManager"
                temp_dir.mkdir(parents=True, exist_ok=True)
                
                temp_exe = temp_dir / "frpc.exe"
                
                # 如果临时文件不存在或源文件更新，则复制
                if not temp_exe.exists() or path.stat().st_mtime > temp_exe.stat().st_mtime:
                    try:
                        import shutil
                        shutil.copy2(str(path), str(temp_exe))
                        # Windows下不需要chmod，但保留以防万一
                        try:
                            temp_exe.chmod(0o755)
                        except:
                            pass  # Windows可能不支持chmod
                        
                        # 保存提取信息，等待界面创建后记录日志
                        self.frpc_extraction_info = f"已从打包资源提取frpc.exe到: {temp_exe}"
                        print(self.frpc_extraction_info)  # 先打印到控制台
                    except Exception as e:
                        error_msg = f"复制frpc.exe失败: {e}"
                        self.frpc_extraction_info = error_msg
                        print(error_msg)  # 先打印到控制台
                        # 如果复制失败，尝试直接使用源文件
                        return path
                else:
                    # 使用已存在的临时文件
                    self.frpc_extraction_info = f"使用已提取的frpc.exe: {temp_exe}"
                
                return temp_exe
        
        return None
    
    def load_settings(self):
        """加载程序设置"""
        default_settings = {
            'enable_tray': True,
            'minimize_to_tray': True,
            'auto_start_service': False,
            'show_notifications': True,
            'log_max_lines': 1000
        }
        
        try:
            if self.settings_file.exists():
                with open(self.settings_file, 'r', encoding='utf-8') as f:
                    settings = toml.load(f)
                # 合并默认设置和加载的设置
                return {**default_settings, **settings}
            else:
                # 首次运行，自动保存默认设置
                self.settings_file.parent.mkdir(parents=True, exist_ok=True)
                with open(self.settings_file, 'w', encoding='utf-8') as f:
                    toml.dump(default_settings, f)
                return default_settings
        except Exception as e:
            print(f"加载设置失败: {e}")
            return default_settings
    
    
    def create_tray_icon(self):
        """创建系统托盘图标"""
        # 创建托盘菜单
        def create_menu():
            return pystray.Menu(
                pystray.MenuItem('显示主界面', self.show_window, default=True),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem('启动服务', self.tray_start_service, 
                               enabled=lambda item: not self.is_running),
                pystray.MenuItem('停止服务', self.tray_stop_service,
                               enabled=lambda item: self.is_running),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem('退出程序', self.quit_app)
            )
        
        # 使用嵌入式图标
        icon_image = create_app_icon()
        self.tray_icon = pystray.Icon(
            "frp_manager",
            icon_image,
            "FRP 客户端管理工具",
            create_menu()
        )
        
        # 在单独的线程中运行托盘图标
        self.tray_thread = threading.Thread(target=self.tray_icon.run, daemon=True)
        self.tray_thread.start()
    
    def on_closing(self):
        """窗口关闭事件处理"""
        # 根据设置决定是最小化到托盘还是退出程序
        if self.settings.get('enable_tray', True) and self.settings.get('minimize_to_tray', True):
            self.root.withdraw()  # 隐藏窗口而不是关闭
        else:
            self.quit_app()  # 完全退出程序
    
    def show_window(self):
        """显示主窗口"""
        self.root.after(0, self._show_window)
    
    def _show_window(self):
        """在主线程中显示窗口"""
        self.root.deiconify()  # 显示窗口
        self.root.lift()  # 提升窗口到最前
        self.root.focus_force()  # 强制获取焦点
    
    def tray_start_service(self):
        """从托盘启动服务"""
        self.root.after(0, self.start_frpc)
    
    def tray_stop_service(self):
        """从托盘停止服务"""
        self.root.after(0, self.stop_frpc)
    
    def quit_app(self):
        """完全退出应用程序"""
        if self.is_running:
            self.stop_frpc()
        if self.tray_icon:
            self.tray_icon.stop()
        self.root.quit()
        self.root.destroy()
        
    def create_widgets(self):
        """创建界面组件"""
        # 创建 Notebook（标签页）
        notebook = ttk.Notebook(self.root)
        notebook.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        
        # 标签页1: 服务器配置
        server_frame = ttk.Frame(notebook)
        notebook.add(server_frame, text="服务器配置")
        self.create_server_config(server_frame)
        
        # 标签页2: 代理配置
        proxy_frame = ttk.Frame(notebook)
        notebook.add(proxy_frame, text="代理配置")
        self.create_proxy_config(proxy_frame)
        
        # 标签页3: 运行控制
        control_frame = ttk.Frame(notebook)
        notebook.add(control_frame, text="运行控制")
        self.create_control_panel(control_frame)
        
        # 标签页4: 程序设置
        settings_frame = ttk.Frame(notebook)
        notebook.add(settings_frame, text="程序设置")
        self.create_settings_panel(settings_frame)
        
        # 底部状态栏
        self.create_status_bar()
        
    def create_server_config(self, parent):
        """创建服务器配置界面"""
        frame = ttk.LabelFrame(parent, text="FRP 服务器设置", padding=15)
        frame.pack(fill=tk.BOTH, expand=True, padx=15, pady=15)
        
        # 服务器地址
        ttk.Label(frame, text="服务器地址:").grid(row=0, column=0, sticky=tk.W, pady=10, padx=(5, 15))
        self.server_addr_var = tk.StringVar()
        entry_addr = ttk.Entry(frame, textvariable=self.server_addr_var, width=45, font=('Microsoft YaHei UI', 9))
        entry_addr.grid(row=0, column=1, pady=10, padx=5, sticky=tk.EW)
        
        # 服务器端口
        ttk.Label(frame, text="服务器端口:").grid(row=1, column=0, sticky=tk.W, pady=10, padx=(5, 15))
        self.server_port_var = tk.StringVar()
        entry_port = ttk.Entry(frame, textvariable=self.server_port_var, width=45, font=('Microsoft YaHei UI', 9))
        entry_port.grid(row=1, column=1, pady=10, padx=5, sticky=tk.EW)
        
        # 配置列权重，使输入框可以拉伸
        frame.columnconfigure(1, weight=1)
        
        # 保存按钮
        save_btn = ttk.Button(frame, text="保存配置", command=self.save_config)
        save_btn.grid(row=2, column=0, columnspan=2, pady=25, ipadx=20)
        
    def create_proxy_config(self, parent):
        """创建代理配置界面"""
        # 上部：代理列表
        list_frame = ttk.LabelFrame(parent, text="代理列表", padding=12)
        list_frame.pack(fill=tk.BOTH, expand=True, padx=15, pady=(10, 8))
        
        # 创建 Treeview
        columns = ("name", "type", "localIP", "localPort", "remotePort")
        self.proxy_tree = ttk.Treeview(list_frame, columns=columns, show='headings', height=8)
        
        self.proxy_tree.heading("name", text="名称")
        self.proxy_tree.heading("type", text="类型")
        self.proxy_tree.heading("localIP", text="本地IP")
        self.proxy_tree.heading("localPort", text="本地端口")
        self.proxy_tree.heading("remotePort", text="远程端口")
        
        self.proxy_tree.column("name", width=150, anchor=tk.W)
        self.proxy_tree.column("type", width=100, anchor=tk.CENTER)
        self.proxy_tree.column("localIP", width=150, anchor=tk.CENTER)
        self.proxy_tree.column("localPort", width=120, anchor=tk.CENTER)
        self.proxy_tree.column("remotePort", width=120, anchor=tk.CENTER)
        
        self.proxy_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        
        # 滚动条
        scrollbar = ttk.Scrollbar(list_frame, orient=tk.VERTICAL, command=self.proxy_tree.yview)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.proxy_tree.configure(yscrollcommand=scrollbar.set)
        
        # 双击加载到表单
        self.proxy_tree.bind("<Double-1>", self.load_proxy_to_form)
        
        # 下部：代理编辑
        edit_frame = ttk.LabelFrame(parent, text="编辑代理", padding=12)
        edit_frame.pack(fill=tk.X, padx=15, pady=(8, 10))
        
        # 第一行：代理名称和类型
        ttk.Label(edit_frame, text="代理名称:").grid(row=0, column=0, sticky=tk.W, pady=8, padx=(5, 10))
        self.proxy_name_var = tk.StringVar()
        ttk.Entry(edit_frame, textvariable=self.proxy_name_var, width=22, 
                 font=('Microsoft YaHei UI', 9)).grid(row=0, column=1, pady=8, padx=5, sticky=tk.EW)
        
        ttk.Label(edit_frame, text="类型:").grid(row=0, column=2, sticky=tk.W, pady=8, padx=(25, 10))
        self.proxy_type_var = tk.StringVar(value="tcp")
        type_combo = ttk.Combobox(edit_frame, textvariable=self.proxy_type_var, width=18, 
                                 state="readonly", font=('Microsoft YaHei UI', 9))
        type_combo['values'] = ("tcp", "udp", "http", "https", "stcp", "xtcp")
        type_combo.grid(row=0, column=3, pady=8, padx=5, sticky=tk.EW)
        
        # 第二行：本地IP和本地端口
        ttk.Label(edit_frame, text="本地IP:").grid(row=1, column=0, sticky=tk.W, pady=8, padx=(5, 10))
        self.proxy_local_ip_var = tk.StringVar(value="127.0.0.1")
        ttk.Entry(edit_frame, textvariable=self.proxy_local_ip_var, width=22,
                 font=('Microsoft YaHei UI', 9)).grid(row=1, column=1, pady=8, padx=5, sticky=tk.EW)
        
        ttk.Label(edit_frame, text="本地端口:").grid(row=1, column=2, sticky=tk.W, pady=8, padx=(25, 10))
        self.proxy_local_port_var = tk.StringVar()
        ttk.Entry(edit_frame, textvariable=self.proxy_local_port_var, width=18,
                 font=('Microsoft YaHei UI', 9)).grid(row=1, column=3, pady=8, padx=5, sticky=tk.EW)
        
        # 第三行：远程端口
        ttk.Label(edit_frame, text="远程端口:").grid(row=2, column=0, sticky=tk.W, pady=8, padx=(5, 10))
        self.proxy_remote_port_var = tk.StringVar()
        ttk.Entry(edit_frame, textvariable=self.proxy_remote_port_var, width=22,
                 font=('Microsoft YaHei UI', 9)).grid(row=2, column=1, pady=8, padx=5, sticky=tk.EW)
        
        # 配置列权重
        edit_frame.columnconfigure(1, weight=1)
        edit_frame.columnconfigure(3, weight=1)
        
        # 按钮组
        button_frame = ttk.Frame(edit_frame)
        button_frame.grid(row=3, column=0, columnspan=4, pady=15)
        
        ttk.Button(button_frame, text="添加代理", command=self.add_proxy, 
                  width=12).pack(side=tk.LEFT, padx=8)
        ttk.Button(button_frame, text="更新选中", command=self.update_proxy,
                  width=12).pack(side=tk.LEFT, padx=8)
        ttk.Button(button_frame, text="删除选中", command=self.delete_proxy,
                  width=12).pack(side=tk.LEFT, padx=8)
        ttk.Button(button_frame, text="清空表单", command=self.clear_proxy_form,
                  width=12).pack(side=tk.LEFT, padx=8)
        
    def create_control_panel(self, parent):
        """创建运行控制面板"""
        # 上部：控制按钮
        control_frame = ttk.LabelFrame(parent, text="服务控制", padding=15)
        control_frame.pack(fill=tk.X, padx=15, pady=(10, 8))
        
        button_frame = ttk.Frame(control_frame)
        button_frame.pack(pady=5)
        
        self.start_button = ttk.Button(button_frame, text="启动服务", command=self.start_frpc, 
                                       width=18)
        self.start_button.pack(side=tk.LEFT, padx=12)
        
        self.stop_button = ttk.Button(button_frame, text="停止服务", command=self.stop_frpc, 
                                      width=18, state=tk.DISABLED)
        self.stop_button.pack(side=tk.LEFT, padx=12)
        
        self.clear_log_button = ttk.Button(button_frame, text="清空日志", command=self.clear_log, 
                                           width=18)
        self.clear_log_button.pack(side=tk.LEFT, padx=12)
        
        # 下部：日志显示
        log_frame = ttk.LabelFrame(parent, text="运行日志", padding=12)
        log_frame.pack(fill=tk.BOTH, expand=True, padx=15, pady=(8, 10))
        
        self.log_text = scrolledtext.ScrolledText(log_frame, wrap=tk.WORD, height=20, 
                                                  font=("Consolas", 9))
        self.log_text.pack(fill=tk.BOTH, expand=True)
    
    def create_settings_panel(self, parent):
        """创建程序设置面板"""
        # 托盘设置
        tray_frame = ttk.LabelFrame(parent, text="系统托盘设置", padding=15)
        tray_frame.pack(fill=tk.X, padx=15, pady=(10, 8))
        
        self.enable_tray_var = tk.BooleanVar(value=self.settings.get('enable_tray', True))
        self.enable_tray_var.trace_add('write', lambda *args: self.auto_save_setting('enable_tray', self.enable_tray_var.get()))
        ttk.Checkbutton(tray_frame, text="启用系统托盘功能（需重启）", 
                       variable=self.enable_tray_var).grid(row=0, column=0, sticky=tk.W, pady=5)
        
        self.minimize_to_tray_var = tk.BooleanVar(value=self.settings.get('minimize_to_tray', True))
        self.minimize_to_tray_var.trace_add('write', lambda *args: self.auto_save_setting('minimize_to_tray', self.minimize_to_tray_var.get()))
        ttk.Checkbutton(tray_frame, text="关闭窗口时最小化到托盘（立即生效）", 
                       variable=self.minimize_to_tray_var).grid(row=1, column=0, sticky=tk.W, pady=5)
        
        ttk.Label(tray_frame, text="提示: 设置会自动保存", 
                 foreground="gray").grid(row=2, column=0, sticky=tk.W, pady=(10, 0))
        
        # 启动设置
        startup_frame = ttk.LabelFrame(parent, text="启动设置", padding=15)
        startup_frame.pack(fill=tk.X, padx=15, pady=8)
        
        self.auto_start_service_var = tk.BooleanVar(value=self.settings.get('auto_start_service', False))
        self.auto_start_service_var.trace_add('write', lambda *args: self.auto_save_setting('auto_start_service', self.auto_start_service_var.get()))
        ttk.Checkbutton(startup_frame, text="程序启动时自动启动FRP服务（下次启动生效）", 
                       variable=self.auto_start_service_var).grid(row=0, column=0, sticky=tk.W, pady=5)
        
        # 通知设置
        notification_frame = ttk.LabelFrame(parent, text="通知设置", padding=15)
        notification_frame.pack(fill=tk.X, padx=15, pady=8)
        
        self.show_notifications_var = tk.BooleanVar(value=self.settings.get('show_notifications', True))
        self.show_notifications_var.trace_add('write', lambda *args: self.auto_save_setting('show_notifications', self.show_notifications_var.get()))
        ttk.Checkbutton(notification_frame, text="显示服务启动/停止通知（立即生效）", 
                       variable=self.show_notifications_var).grid(row=0, column=0, sticky=tk.W, pady=5)
        
        # 日志设置
        log_settings_frame = ttk.LabelFrame(parent, text="日志设置", padding=15)
        log_settings_frame.pack(fill=tk.X, padx=15, pady=8)
        
        ttk.Label(log_settings_frame, text="日志最大行数:").grid(row=0, column=0, sticky=tk.W, pady=5)
        self.log_max_lines_var = tk.IntVar(value=self.settings.get('log_max_lines', 1000))
        self.log_max_lines_var.trace_add('write', lambda *args: self.auto_save_setting('log_max_lines', self.log_max_lines_var.get()))
        log_spinbox = ttk.Spinbox(log_settings_frame, from_=100, to=10000, increment=100,
                                  textvariable=self.log_max_lines_var, width=15)
        log_spinbox.grid(row=0, column=1, sticky=tk.W, pady=5, padx=(10, 0))
        
        ttk.Label(log_settings_frame, text="（日志超过此行数时自动清理，自动保存）", 
                 foreground="gray").grid(row=1, column=0, columnspan=2, sticky=tk.W, pady=5)
        
        # 配置文件管理
        config_frame = ttk.LabelFrame(parent, text="配置文件管理", padding=15)
        config_frame.pack(fill=tk.X, padx=15, pady=8)
        
        ttk.Label(config_frame, text="配置文件位置:").grid(row=0, column=0, sticky=tk.W, pady=5)
        config_path_label = ttk.Label(config_frame, text=str(self.config_file), 
                                      foreground="blue", cursor="hand2")
        config_path_label.grid(row=0, column=1, sticky=tk.W, pady=5, padx=(10, 0))
        config_path_label.bind("<Button-1>", lambda e: self.open_config_directory())
        
        ttk.Label(config_frame, text="（点击路径可打开配置文件所在目录）", 
                 foreground="gray").grid(row=1, column=0, columnspan=2, sticky=tk.W, pady=5)
        
        # 配置文件操作按钮
        config_btn_frame = ttk.Frame(config_frame)
        config_btn_frame.grid(row=2, column=0, columnspan=2, pady=(10, 0))
        
        ttk.Button(config_btn_frame, text="打开配置目录", command=self.open_config_directory,
                  width=18).pack(side=tk.LEFT, padx=5)
        ttk.Button(config_btn_frame, text="删除配置文件", command=self.delete_config_file,
                  width=18).pack(side=tk.LEFT, padx=5)
        ttk.Button(config_btn_frame, text="重置配置", command=self.reset_config_file,
                  width=18).pack(side=tk.LEFT, padx=5)
        
        # 操作按钮
        button_frame = ttk.Frame(parent)
        button_frame.pack(fill=tk.X, padx=15, pady=20)
        
        ttk.Button(button_frame, text="查看当前设置", command=self.apply_settings, 
                  width=20).pack(side=tk.LEFT, padx=5)
        ttk.Button(button_frame, text="恢复默认设置", command=self.reset_settings, 
                  width=20).pack(side=tk.LEFT, padx=5)
    
    def auto_save_setting(self, key, value):
        """自动保存单个设置项（当设置改变时自动调用）"""
        try:
            # 更新设置字典
            self.settings[key] = value
            
            # 立即保存到文件
            self.save_settings_to_file()
            
            # 记录日志
            self.log_message(f"设置已自动保存: {key} = {value}")
            
        except Exception as e:
            print(f"自动保存设置失败: {e}")
    
    def apply_settings(self):
        """查看当前设置（通过按钮调用）"""
        try:
            # 显示当前设置状态
            settings_info = "当前设置状态:\n\n"
            settings_info += f"• 启用系统托盘: {'是' if self.settings.get('enable_tray') else '否'}\n"
            settings_info += f"• 最小化到托盘: {'是' if self.settings.get('minimize_to_tray') else '否'}\n"
            settings_info += f"• 自动启动服务: {'是' if self.settings.get('auto_start_service') else '否'}\n"
            settings_info += f"• 显示通知: {'是' if self.settings.get('show_notifications') else '否'}\n"
            settings_info += f"• 日志最大行数: {self.settings.get('log_max_lines')}\n"
            settings_info += f"\n配置文件: {self.settings_file}\n"
            settings_info += "\n所有设置已自动保存"
            
            messagebox.showinfo("当前设置", settings_info)
                
        except Exception as e:
            error_msg = f"查看设置失败: {str(e)}"
            messagebox.showerror("错误", error_msg)
    
    def save_settings_to_file(self):
        """保存设置到文件（内部方法，不显示提示）"""
        try:
            # 确保目录存在
            self.settings_file.parent.mkdir(parents=True, exist_ok=True)
            
            with open(self.settings_file, 'w', encoding='utf-8') as f:
                toml.dump(self.settings, f)
                
        except Exception as e:
            raise Exception(f"保存设置文件失败: {str(e)}")
    
    def reset_settings(self):
        """重置为默认设置"""
        if messagebox.askyesno("确认", "确定要恢复默认设置吗？\n\n这将立即应用并自动保存。"):
            # 更新UI（trace会自动保存）
            self.enable_tray_var.set(True)
            self.minimize_to_tray_var.set(True)
            self.auto_start_service_var.set(False)
            self.show_notifications_var.set(True)
            self.log_max_lines_var.set(1000)
            
            self.log_message("设置已恢复为默认值并自动保存")
            messagebox.showinfo("成功", "设置已恢复为默认值\n所有设置已自动保存")
    
    def open_config_directory(self):
        """打开配置文件所在目录"""
        try:
            config_dir = self.config_file.parent
            if not config_dir.exists():
                config_dir.mkdir(parents=True, exist_ok=True)
            
            # 在Windows上使用explorer打开目录
            if sys.platform == 'win32':
                os.startfile(str(config_dir))
            else:
                # 其他平台使用默认方式
                import subprocess
                subprocess.Popen(['xdg-open', str(config_dir)])
            
            self.log_message(f"已打开配置目录: {config_dir}")
        except Exception as e:
            messagebox.showerror("错误", f"打开目录失败: {str(e)}")
    
    def delete_config_file(self):
        """删除配置文件"""
        if self.is_running:
            messagebox.showwarning("警告", "请先停止服务后再删除配置文件")
            return
        
        if not self.config_file.exists() and not self.settings_file.exists():
            messagebox.showinfo("提示", "配置文件不存在，无需删除")
            return
        
        result = messagebox.askyesno(
            "确认删除",
            f"确定要删除所有配置文件吗？\n\n"
            f"将删除以下文件：\n"
            f"• FRP配置: {self.config_file}\n"
            f"• 程序设置: {self.settings_file}\n\n"
            "删除后将清空所有配置和设置。\n"
            "程序将在下次启动时重新创建默认配置。\n\n"
            "是否继续？"
        )
        
        if result:
            try:
                deleted_files = []
                
                # 删除FRP配置文件
                if self.config_file.exists():
                    self.config_file.unlink()
                    deleted_files.append("FRP配置文件")
                    self.log_message("FRP配置文件已删除")
                
                # 删除程序设置文件
                if self.settings_file.exists():
                    self.settings_file.unlink()
                    deleted_files.append("程序设置文件")
                    self.log_message("程序设置文件已删除")
                
                # 重新加载默认配置
                self.config = {
                    'serverAddr': '',
                    'serverPort': 7000,
                    'proxies': []
                }
                self.server_addr_var.set('')
                self.server_port_var.set('')
                self.refresh_proxy_list()
                
                # 重新加载默认设置
                self.settings = {
                    'enable_tray': True,
                    'minimize_to_tray': True,
                    'auto_start_service': False,
                    'show_notifications': True,
                    'log_max_lines': 1000
                }
                
                deleted_msg = "、".join(deleted_files)
                messagebox.showinfo(
                    "删除成功", 
                    f"已删除：{deleted_msg}\n\n"
                    "所有配置已清空，请重新配置。\n"
                    "建议重启程序以应用默认设置。"
                )
                self.status_bar.config(text="所有配置已删除，请重新配置")
                
            except Exception as e:
                messagebox.showerror("错误", f"删除配置文件失败: {str(e)}")
    
    def reset_config_file(self):
        """重置配置文件为默认值"""
        if self.is_running:
            messagebox.showwarning("警告", "请先停止服务后再重置配置")
            return
        
        result = messagebox.askyesno(
            "确认重置",
            "确定要重置所有配置文件为默认值吗？\n\n"
            "这将重置：\n"
            "• FRP服务器和代理配置\n"
            "• 程序设置（托盘、通知等）\n\n"
            "是否继续？"
        )
        
        if result:
            try:
                # 创建默认FRP配置
                self.config = {
                    'serverAddr': '',
                    'serverPort': 7000,
                    'proxies': []
                }
                
                # 保存FRP配置到文件
                self.save_config_to_file()
                
                # 更新FRP配置UI
                self.server_addr_var.set('')
                self.server_port_var.set('7000')
                self.refresh_proxy_list()
                
                # 创建默认程序设置
                self.settings = {
                    'enable_tray': True,
                    'minimize_to_tray': True,
                    'auto_start_service': False,
                    'show_notifications': True,
                    'log_max_lines': 1000
                }
                
                # 保存程序设置到文件
                self.save_settings_to_file()
                
                # 更新设置UI
                self.enable_tray_var.set(True)
                self.minimize_to_tray_var.set(True)
                self.auto_start_service_var.set(False)
                self.show_notifications_var.set(True)
                self.log_max_lines_var.set(1000)
                
                self.log_message("所有配置文件已重置为默认值")
                messagebox.showinfo(
                    "重置成功", 
                    "所有配置已重置为默认值：\n\n"
                    "• FRP配置已清空\n"
                    "• 程序设置已恢复默认\n\n"
                    "请重新配置服务器信息和代理。"
                )
                self.status_bar.config(text="所有配置已重置为默认值")
                
            except Exception as e:
                messagebox.showerror("错误", f"重置配置失败: {str(e)}")
        
    def create_status_bar(self):
        """创建状态栏"""
        self.status_bar = ttk.Label(self.root, text="就绪", relief=tk.SUNKEN, anchor=tk.W)
        self.status_bar.pack(side=tk.BOTTOM, fill=tk.X)
        
    def load_config(self):
        """加载配置文件"""
        try:
            if not self.config_file.exists():
                # 配置文件不存在，创建默认配置
                self.log_message("配置文件不存在，创建默认配置")
                self.config = {
                    'serverAddr': '',
                    'serverPort': 7000,
                    'proxies': []
                }
                # 自动保存默认配置
                self.save_config_to_file()
                self.status_bar.config(text="已创建默认配置，请先配置服务器信息")
                return
            
            with open(self.config_file, 'r', encoding='utf-8') as f:
                self.config = toml.load(f)
            
            # 加载服务器配置
            self.server_addr_var.set(self.config.get('serverAddr', ''))
            self.server_port_var.set(str(self.config.get('serverPort', '')))
            
            # 加载代理配置
            self.refresh_proxy_list()
            
            self.log_message("配置加载成功")
            self.status_bar.config(text=f"配置已加载: {self.config_file}")
            
            # 检查是否需要自动启动服务
            if self.settings.get('auto_start_service', False):
                self.root.after(1000, self.auto_start_service_delayed)
            
        except Exception as e:
            self.log_message(f"加载配置失败: {str(e)}")
            # 加载失败也创建默认配置
            self.config = {
                'serverAddr': '',
                'serverPort': 7000,
                'proxies': []
            }
            self.status_bar.config(text="配置加载失败，使用默认配置")
    
    def auto_start_service_delayed(self):
        """延迟自动启动服务"""
        if not self.is_running and self.settings.get('auto_start_service', False):
            self.log_message("正在自动启动FRP服务...")
            self.start_frpc()
            
    def save_config(self):
        """保存配置（从UI调用）"""
        try:
            # 更新服务器配置
            self.config['serverAddr'] = self.server_addr_var.get()
            try:
                self.config['serverPort'] = int(self.server_port_var.get())
            except ValueError:
                messagebox.showerror("错误", "服务器端口必须是数字")
                return
            
            # 保存到文件
            self.save_config_to_file()
            
            messagebox.showinfo("成功", "配置已保存")
            self.log_message("配置保存成功")
            
        except Exception as e:
            messagebox.showerror("错误", f"保存配置失败: {str(e)}")
    
    def save_config_to_file(self):
        """保存配置到文件"""
        try:
            # 确保目录存在
            self.config_file.parent.mkdir(parents=True, exist_ok=True)
            
            # 保存到文件
            with open(self.config_file, 'w', encoding='utf-8') as f:
                toml.dump(self.config, f)
            
        except Exception as e:
            print(f"保存配置文件失败: {str(e)}")
            raise
            
    def refresh_proxy_list(self):
        """刷新代理列表"""
        # 清空列表
        for item in self.proxy_tree.get_children():
            self.proxy_tree.delete(item)
        
        # 添加代理
        proxies = self.config.get('proxies', [])
        for proxy in proxies:
            self.proxy_tree.insert('', tk.END, values=(
                proxy.get('name', ''),
                proxy.get('type', ''),
                proxy.get('localIP', ''),
                proxy.get('localPort', ''),
                proxy.get('remotePort', '')
            ))
            
    def add_proxy(self):
        """添加代理"""
        try:
            name = self.proxy_name_var.get().strip()
            if not name:
                messagebox.showwarning("警告", "请输入代理名称")
                return
            
            # 检查是否已存在
            proxies = self.config.get('proxies', [])
            if any(p.get('name') == name for p in proxies):
                messagebox.showwarning("警告", f"代理名称 '{name}' 已存在")
                return
            
            proxy = {
                'name': name,
                'type': self.proxy_type_var.get(),
                'localIP': self.proxy_local_ip_var.get(),
                'localPort': int(self.proxy_local_port_var.get()),
                'remotePort': int(self.proxy_remote_port_var.get())
            }
            
            if 'proxies' not in self.config:
                self.config['proxies'] = []
            self.config['proxies'].append(proxy)
            
            self.save_config()
            self.refresh_proxy_list()
            self.clear_proxy_form()
            self.log_message(f"添加代理: {name}")
            
        except ValueError:
            messagebox.showerror("错误", "端口必须是数字")
        except Exception as e:
            messagebox.showerror("错误", f"添加代理失败: {str(e)}")
            
    def update_proxy(self):
        """更新选中的代理"""
        selected = self.proxy_tree.selection()
        if not selected:
            messagebox.showwarning("警告", "请先选择要更新的代理")
            return
        
        try:
            item = self.proxy_tree.item(selected[0])
            old_name = item['values'][0]
            
            # 找到并更新代理
            proxies = self.config.get('proxies', [])
            for proxy in proxies:
                if proxy.get('name') == old_name:
                    proxy['name'] = self.proxy_name_var.get().strip()
                    proxy['type'] = self.proxy_type_var.get()
                    proxy['localIP'] = self.proxy_local_ip_var.get()
                    proxy['localPort'] = int(self.proxy_local_port_var.get())
                    proxy['remotePort'] = int(self.proxy_remote_port_var.get())
                    break
            
            self.save_config()
            self.refresh_proxy_list()
            self.clear_proxy_form()
            self.log_message(f"更新代理: {old_name}")
            
        except ValueError:
            messagebox.showerror("错误", "端口必须是数字")
        except Exception as e:
            messagebox.showerror("错误", f"更新代理失败: {str(e)}")
            
    def delete_proxy(self):
        """删除选中的代理"""
        selected = self.proxy_tree.selection()
        if not selected:
            messagebox.showwarning("警告", "请先选择要删除的代理")
            return
        
        item = self.proxy_tree.item(selected[0])
        name = item['values'][0]
        
        if messagebox.askyesno("确认", f"确定要删除代理 '{name}' 吗？"):
            proxies = self.config.get('proxies', [])
            self.config['proxies'] = [p for p in proxies if p.get('name') != name]
            
            self.save_config()
            self.refresh_proxy_list()
            self.clear_proxy_form()
            self.log_message(f"删除代理: {name}")
            
    def load_proxy_to_form(self, event):
        """双击加载代理到表单"""
        selected = self.proxy_tree.selection()
        if not selected:
            return
        
        item = self.proxy_tree.item(selected[0])
        values = item['values']
        
        self.proxy_name_var.set(values[0])
        self.proxy_type_var.set(values[1])
        self.proxy_local_ip_var.set(values[2])
        self.proxy_local_port_var.set(values[3])
        self.proxy_remote_port_var.set(values[4])
        
    def clear_proxy_form(self):
        """清空代理表单"""
        self.proxy_name_var.set("")
        self.proxy_type_var.set("tcp")
        self.proxy_local_ip_var.set("127.0.0.1")
        self.proxy_local_port_var.set("")
        self.proxy_remote_port_var.set("")
        
    def start_frpc(self):
        """启动 frpc 服务"""
        if self.is_running:
            messagebox.showwarning("警告", "服务已在运行中")
            return
        
        if not self.frpc_exe.exists():
            messagebox.showerror("错误", f"找不到 frpc.exe: {self.frpc_exe}")
            return
        
        try:
            self.log_message("正在启动 FRP 客户端...")
            
            # 启动进程
            self.process = subprocess.Popen(
                [str(self.frpc_exe), '-c', str(self.config_file)],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                stdin=subprocess.PIPE,
                cwd=str(self.base_path),
                creationflags=subprocess.CREATE_NO_WINDOW,
                text=True,
                encoding='utf-8',
                errors='ignore'
            )
            
            self.is_running = True
            self.start_button.config(state=tk.DISABLED)
            self.stop_button.config(state=tk.NORMAL)
            self.status_bar.config(text="服务运行中")
            
            # 启动日志读取线程
            self.stop_log_thread = False
            self.log_thread = threading.Thread(target=self.read_log, daemon=True)
            self.log_thread.start()
            
            self.log_message("FRP 客户端启动成功")
            
            # 显示通知
            if self.settings.get('show_notifications', True):
                messagebox.showinfo("服务已启动", "FRP 客户端已成功启动")
            
        except Exception as e:
            messagebox.showerror("错误", f"启动失败: {str(e)}")
            self.is_running = False
            
    def stop_frpc(self):
        """停止 frpc 服务"""
        if not self.is_running:
            return
        
        try:
            self.log_message("正在停止 FRP 客户端...")
            
            # 停止日志线程
            self.stop_log_thread = True
            
            # 终止进程
            if self.process:
                self.process.terminate()
                self.process.wait(timeout=5)
                self.process = None
            
            self.is_running = False
            self.start_button.config(state=tk.NORMAL)
            self.stop_button.config(state=tk.DISABLED)
            self.status_bar.config(text="服务已停止")
            
            self.log_message("FRP 客户端已停止")
            
            # 显示通知
            if self.settings.get('show_notifications', True):
                messagebox.showinfo("服务已停止", "FRP 客户端已成功停止")
            
        except Exception as e:
            messagebox.showerror("错误", f"停止失败: {str(e)}")
            
    def read_log(self):
        """读取日志输出"""
        try:
            while not self.stop_log_thread and self.process:
                line = self.process.stdout.readline()
                if not line:
                    break
                self.log_message(line.strip(), prefix=False)
        except Exception as e:
            self.log_message(f"日志读取错误: {str(e)}")
        finally:
            if self.is_running:
                self.root.after(0, self.stop_frpc)
                
    def log_message(self, message, prefix=True):
        """添加日志消息"""
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        if prefix:
            log_text = f"[{timestamp}] {message}\n"
        else:
            log_text = f"{message}\n"
        
        self.log_text.insert(tk.END, log_text)
        self.log_text.see(tk.END)
        
        # 检查日志行数，超过限制则删除旧日志
        max_lines = self.settings.get('log_max_lines', 1000)
        current_lines = int(self.log_text.index('end-1c').split('.')[0])
        if current_lines > max_lines:
            # 删除超出部分的日志（保留最新的max_lines行）
            delete_lines = current_lines - max_lines
            self.log_text.delete('1.0', f'{delete_lines}.0')
        
    def clear_log(self):
        """清空日志"""
        self.log_text.delete(1.0, tk.END)


def main():
    root = tk.Tk()
    app = FrpcManager(root)
    root.mainloop()


if __name__ == "__main__":
    main()

