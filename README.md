# Hotel 酒店预订管理系统

Web 课程小组作业：一个基于 Flask 的酒店网站，包含客人在线预订、前台办理和后台管理三部分。

## 功能

- **客人端**：浏览房型、注册登录、在线预订、查看和支付订单
- **前台**：散客入住登记、房间状态查看、订单处理
- **后台管理**：房间管理、房价设置、订单管理、员工管理、操作审计日志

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
