import tkinter as tk
from tkinter import ttk, messagebox
import psutil
import os

# Windows 关键系统进程白名单 (小写匹配)
SYSTEM_WHITELIST = {
    'system', 'registry', 'smss.exe', 'csrss.exe', 'wininit.exe', 
    'services.exe', 'lsass.exe', 'svchost.exe', 'winlogon.exe', 
    'explorer.exe', 'taskmgr.exe', 'spoolsv.exe', 'dwm.exe'
}

class PortManagerApp:
    def __init__(self, root):
        self.root = root
        self.root.title("全能端口与进程管理器 v3.1 (即时筛选版)")
        self.root.geometry("950x650")
        
        # --- 新增：用于缓存进程数据的列表，实现快速筛选 ---
        self.cache_proc_list = []
        
        # 设置样式
        style = ttk.Style()
        style.theme_use('clam')
        style.configure('Treeview', rowheight=25)
        
        # 创建选项卡容器
        self.notebook = ttk.Notebook(root)
        self.notebook.pack(expand=True, fill='both', padx=5, pady=5)
        
        # --- 面板 1: 端口查询 ---
        self.tab_port = ttk.Frame(self.notebook)
        self.notebook.add(self.tab_port, text='端口查询 & 查杀')
        self.setup_port_tab()
        
        # --- 面板 2: 进程扫描 ---
        self.tab_proc = ttk.Frame(self.notebook)
        self.notebook.add(self.tab_proc, text='进程全网扫描')
        self.setup_proc_tab()

    def create_scrolled_tree(self, parent, columns, headers):
        frame = ttk.Frame(parent)
        scrollbar = ttk.Scrollbar(frame, orient="vertical")
        tree = ttk.Treeview(frame, columns=columns, show='headings', 
                            yscrollcommand=scrollbar.set)
        scrollbar.config(command=tree.yview)
        tree.pack(side='left', fill='both', expand=True)
        scrollbar.pack(side='right', fill='y')
        self.setup_tree_columns(tree, columns, headers)
        return frame, tree

    def setup_port_tab(self):
        frame_top = ttk.Frame(self.tab_port)
        frame_top.pack(fill='x', padx=10, pady=10)
        
        ttk.Label(frame_top, text="输入端口号:").pack(side='left', padx=5)
        self.port_entry = ttk.Entry(frame_top, width=15)
        self.port_entry.pack(side='left', padx=5)
        # 端口查询通常是精确匹配，保留回车触发即可，也可改为 KeyRelease，但数字输入容易误触
        self.port_entry.bind('<Return>', lambda e: self.search_by_port(silent_if_empty=False))
        
        btn_search = ttk.Button(frame_top, text="查询占用", 
                                command=lambda: self.search_by_port(silent_if_empty=False))
        btn_search.pack(side='left', padx=5)
        
        btn_kill = ttk.Button(frame_top, text="⚠ 强制结束选中进程", 
                              command=lambda: self.kill_process_action(self.tree_port, self.search_by_port_callback))
        btn_kill.pack(side='left', padx=20)
        
        columns = ('pid', 'name', 'status', 'port', 'path')
        headers = {'pid': 'PID', 'name': '进程名称', 'status': '状态', 
                   'port': '端口', 'path': '文件绝对路径'}
        
        frame_tree, self.tree_port = self.create_scrolled_tree(self.tab_port, columns, headers)
        
        self.tree_port.column('pid', width=60)
        self.tree_port.column('name', width=150)
        self.tree_port.column('status', width=80)
        self.tree_port.column('port', width=80)
        self.tree_port.column('path', width=400)
        
        frame_tree.pack(expand=True, fill='both', padx=10, pady=5)

    def setup_proc_tab(self):
        frame_top = ttk.Frame(self.tab_proc)
        frame_top.pack(fill='x', padx=10, pady=10)
        
        ttk.Label(frame_top, text="筛选进程名:").pack(side='left', padx=5)
        self.proc_entry = ttk.Entry(frame_top, width=20)
        self.proc_entry.pack(side='left', padx=5)
        
        # --- 修改点：绑定 KeyRelease 事件，实现实时筛选 ---
        # 只要松开键盘按键，就触发 render_proc_tree 进行过滤显示
        self.proc_entry.bind('<KeyRelease>', lambda e: self.render_proc_tree())
        
        btn_scan = ttk.Button(frame_top, text="全网扫描 / 刷新数据", command=self.scan_all_processes)
        btn_scan.pack(side='left', padx=5)

        btn_kill = ttk.Button(frame_top, text="⚠ 结束进程", 
                              command=lambda: self.kill_process_action(self.tree_proc, self.scan_all_processes))
        btn_kill.pack(side='left', padx=20)

        columns = ('pid', 'name', 'ports', 'path')
        headers = {'pid': 'PID', 'name': '进程名称', 'ports': '占用端口列表', 'path': '文件绝对路径'}
        
        frame_tree, self.tree_proc = self.create_scrolled_tree(self.tab_proc, columns, headers)
        
        self.tree_proc.column('pid', width=60)
        self.tree_proc.column('name', width=150)
        self.tree_proc.column('ports', width=200)
        self.tree_proc.column('path', width=400)
        
        frame_tree.pack(expand=True, fill='both', padx=10, pady=5)
        
        # 初始化时自动扫描一次，避免列表空白
        self.root.after(500, self.scan_all_processes)

    def setup_tree_columns(self, tree, columns, headers):
        for col in columns:
            tree.heading(col, text=headers.get(col, col),
                         command=lambda c=col: self.sort_column(tree, c, False))

    def sort_column(self, tree, col, reverse):
        l = [(tree.set(k, col), k) for k in tree.get_children('')]
        try:
            l.sort(key=lambda t: int(t[0].split(',')[0]) if t[0] and t[0].split(',')[0].isdigit() else 0, reverse=reverse)
        except ValueError:
            l.sort(key=lambda t: t[0].lower(), reverse=reverse)

        for index, (val, k) in enumerate(l):
            tree.move(k, '', index)
        tree.heading(col, command=lambda: self.sort_column(tree, col, not reverse))

    def get_process_details(self, pid):
        try:
            proc = psutil.Process(pid)
            # 使用 name() 和 exe() 获取信息，处理可能的异常
            return {'name': proc.name(), 'path': proc.exe(), 'status': proc.status()}
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            return {'name': "未知/拒绝访问", 'path': "权限不足", 'status': "Unknown"}

    def kill_process_action(self, tree_widget, refresh_callback):
        selected_item = tree_widget.selection()
        if not selected_item:
            messagebox.showwarning("提示", "请先选择一个进程")
            return
            
        item_data = tree_widget.item(selected_item[0])
        pid = item_data['values'][0]
        p_name = item_data['values'][1]
        
        self.safe_kill_process(pid, p_name, refresh_callback)

    def safe_kill_process(self, pid, p_name, refresh_callback):
        if str(p_name).lower() in SYSTEM_WHITELIST:
            warning_msg = (f"警告！进程 '{p_name}' (PID: {pid}) 似乎是系统关键进程。\n强制结束可能导致系统崩溃。\n确定继续吗？")
            if not messagebox.askyesno("高危操作警告", warning_msg, icon='warning'):
                return

        elif not messagebox.askyesno("确认", f"确定要强制结束进程 {p_name} (PID: {pid}) 吗？"):
            return

        try:
            p = psutil.Process(pid)
            p.terminate()
            p.wait(timeout=3)
            messagebox.showinfo("成功", f"进程 {pid} 已结束。")
            
            try:
                refresh_callback(silent_if_empty=True)
            except TypeError:
                refresh_callback() 
                
        except (psutil.NoSuchProcess, psutil.AccessDenied) as e:
            messagebox.showerror("失败", f"无法结束进程: {str(e)}\n提示: 系统关键进程或权限不足。")

    def search_by_port_callback(self, silent_if_empty=True):
        self.search_by_port(silent_if_empty=silent_if_empty)

    def search_by_port(self, silent_if_empty=False):
        target_port_str = self.port_entry.get().strip()
        if not target_port_str.isdigit():
            if not silent_if_empty:
                messagebox.showerror("错误", "请输入有效的数字端口号")
            return
        target_port = int(target_port_str)
        
        for item in self.tree_port.get_children():
            self.tree_port.delete(item)
            
        found = False
        try:
            for conn in psutil.net_connections(kind='inet'):
                if conn.laddr.port == target_port:
                    found = True
                    pid = conn.pid
                    if pid:
                        info = self.get_process_details(pid)
                        self.tree_port.insert('', 'end', values=(
                            pid, info['name'], info['status'], target_port, info['path']
                        ))
        except psutil.AccessDenied:
            messagebox.showwarning("权限不足", "无法扫描，请以管理员身份运行。")
            return

        if not found and not silent_if_empty:
            messagebox.showinfo("结果", f"端口 {target_port} 当前未被占用。")

    # --- 核心修改：将数据获取和数据显示分离 ---

    def scan_all_processes(self):
        """
        阶段1：从系统获取数据，并更新到 self.cache_proc_list 缓存中
        不直接操作 UI，而是调用 render_proc_tree
        """
        # 清空缓存
        self.cache_proc_list = []
        proc_map = {}
        
        # 可以在这里加一个简单的 Loading 提示，或者让鼠标变漏斗，因为 net_connections 可能耗时
        self.root.config(cursor="watch")
        self.root.update_idletasks()
        
        try:
            # 1. 扫描网络连接
            for conn in psutil.net_connections(kind='inet'):
                if conn.pid:
                    if conn.pid not in proc_map:
                        proc_map[conn.pid] = {'ports': set()}
                    proc_map[conn.pid]['ports'].add(conn.laddr.port)
            
            # 2. 整理数据结构
            for pid, data in proc_map.items():
                info = self.get_process_details(pid)
                p_name = info['name']
                p_path = info['path']
                ports_str = ", ".join(map(str, sorted(list(data['ports']))))
                
                # 将元组数据存入缓存：(pid, name, ports, path)
                self.cache_proc_list.append((pid, p_name, ports_str, p_path))
                
        except Exception as e:
            messagebox.showerror("错误", f"扫描失败: {str(e)}")
        finally:
            self.root.config(cursor="")
        
        # 数据获取完毕，执行显示
        self.render_proc_tree()

    def render_proc_tree(self):
        """
        阶段2：根据文本框内容，从缓存中筛选并渲染表格
        """
        # 1. 获取筛选关键词
        filter_text = self.proc_entry.get().strip().lower()
        
        # 2. 清空表格
        for item in self.tree_proc.get_children():
            self.tree_proc.delete(item)
            
        # 3. 遍历缓存并筛选
        for item_data in self.cache_proc_list:
            # item_data: (pid, name, ports, path)
            # 这里我们主要匹配 进程名(name) 或 端口(ports) 或 PID
            pid, name, ports, path = item_data
            
            # 构造搜索字符串，包含名字和端口，方便用户搜端口号也能出来
            searchable_str = f"{name} {ports} {pid}".lower()
            
            if filter_text in searchable_str:
                self.tree_proc.insert('', 'end', values=item_data)

if __name__ == "__main__":
    try:
        from ctypes import windll
        windll.shcore.SetProcessDpiAwareness(1)
    except:
        pass

    root = tk.Tk()
    app = PortManagerApp(root)
    root.mainloop()
