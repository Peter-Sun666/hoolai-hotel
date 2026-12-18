# Hoolai 酒店预订与管理系统

**Hoolai Hotel Booking & Management System**

这是一个基于 Flask 的 Web 课程小组项目。客人可以在线选房和预订，前台可以处理入住与换房，管理员可以维护房价、客房和员工权限。

## 核心功能

| 角色 | 可执行的操作 |
| --- | --- |
| 客人 | 浏览房型、注册登录、在线预订、查看和支付订单 |
| 前台 | 查询房态、登记散客入住、处理订单和换房 |
| 管理员 | 管理客房、调整房价、查看订单、管理员工账号和查阅操作日志 |

## 房价与订单

- 调整房价后，已有订单保留预订时的价格。
- 如果两位管理员先后提交同一版房价表，系统会提示后提交者重新加载，避免覆盖已保存的修改。
- 管理员可以通过审计日志追溯调价和换房操作。

## 技术栈

- Python 3.10 及以上
- Flask、Flask-Login、Flask-WTF、Flask-SQLAlchemy
- SQLite 数据库
- HTML / CSS / JavaScript（Jinja2 模板）

## 目录结构

```
app.py            程序入口和主要路由
admin_panel.py    后台管理
front_desk.py     前台功能
booking.py        预订和房态逻辑
models.py         数据库模型
forms.py          表单定义
audit.py          审计日志
data.py           房型数据
templates/        页面模板
static/           样式、脚本和图片
requirements.txt  依赖列表
start.bat         Windows 一键启动脚本
```

## 运行方法

**Windows：** 双击 `start.bat`，脚本会自动创建虚拟环境、安装依赖，然后打开 http://127.0.0.1:5003/

**Windows（PowerShell）**

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py
```

**macOS / Linux**

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python app.py
```

然后在浏览器打开 http://127.0.0.1:5003/

> 第一次启动时会在 `instance/` 目录下自动建好数据库，并写入演示用的房间和房价数据。

## 从旧版升级

请先停止服务并备份 `instance/hotel.sqlite3`。如果旧库的 `room_rates` 表缺少 `version` 列，请在该数据库中执行一次以下 SQL，再启动应用。新建数据库无需执行。

```sql
ALTER TABLE room_rates ADD COLUMN version INTEGER NOT NULL DEFAULT 0;
```
