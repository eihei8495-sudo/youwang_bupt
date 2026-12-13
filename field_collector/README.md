# 邮往直前 · 手机端校园实地采集小工具

独立于主程序之外的轻量 HTML5 采集工具，单手秒表计时、**锁屏走路不掉秒**、自动存手机本地防丢失。

## 手机打开方式（二选一）

### 方式 A：同一 Wi-Fi 扫码/输网址打开（最推荐，手机可离线收藏）
1. 在电脑终端运行：
   ```powershell
   cd e:\雏雁\field_collector
   python -m http.server 8090 --bind 0.0.0.0
   ```
2. 手机浏览器访问 `http://你的电脑IP:8090`（打开一次后，即使离开 Wi-Fi 也能在页面里继续单机计时和保存，最后再点底部「复制 JSON」或「导出 CSV」）。

### 方式 B：纯文件发送
直接把 `index.html` 通过微信发给手机，用手机系统浏览器（Chrome / Edge / Safari）打开即可全离线使用。

## 测完如何一键写入沙河地图？
把手机导出的 `bupt_shahe_field_xxxx.json` 传回电脑，运行：
```powershell
python e:\雏雁\field_collector\apply_to_map.py bupt_shahe_field_xxxx.json
```
脚本会自动取双向步行均值、跑 **Floyd-Warshall 最短路**补全整个对称矩阵、算电梯 **P75** 并更新 `e:\雏雁\data\campus_bupt_shahe.json`！
