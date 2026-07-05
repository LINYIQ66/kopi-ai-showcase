# ☕ KOPI AI Showcase

KOPI AI Agent — 全栈 AI 应用展示

## 📈 KOPI AI Stock Genius

全美股突变检测 + 六维分析平台

- 12,000+ 只美股搜索（代码/公司名/中文）
- 🔥 实时突变检测（TradingView 筛选 + 历史质量过滤）
- 📊 六维分析（价格趋势/估值/财报/动量/新闻/综合评分）
- 📉 K线图（LightweightCharts）
- 🕸️ 雷达图可视化
- 咖啡金主题，完美适配手机端

**文件：**
- `stock-genius-server.py` — FastAPI 后端（全美股搜索 + 突变检测 + 分析）
- `stock-genius.html` — 前端单页应用

## 💬 KOPI AI Playground

多模态 AI 对话平台，支持联网搜索

- 💬 Chat（流式对话 + 🌐 联网搜索）
- 🖼 Image（分析 + 搜索 + AI生成）
- 🎬 Video（视频搜索）
- 💻 Code（代码生成）
- 🎮 Game（游戏生成）
- 🔊 TTS（语音合成）
- 🎵 Music（AI 音乐生成）
- 🤖 AI 员工（多角色 Agent）

**联网搜索架构：** Google News RSS + Wikipedia API + DuckDuckGo → 关键词提取 → 注入LLM上下文

**文件：**
- `mimo-playground-app.py` — Flask 后端
- `mimo-playground-index.html` — 前端单页应用

## 🚀 部署

### Stock Genius
```bash
pip install fastapi uvicorn httpx
# 设置 Alpaca API keys
export STOCK_API_KEY=your_key
export STOCK_API_SECRET=your_secret
python stock-genius-server.py  # 端口 8787
```

### Mimo Playground
```bash
pip install flask flask-cors edge-tts
# 设置 API keys
export KOPI_API_KEY=your_kopi_key
export MCP_API_KEY=your_mcp_key
python mimo-playground-app.py  # 端口 8790
```

## 🔧 技术栈

- **后端：** Python, FastAPI, Flask
- **前端：** 原生 HTML/CSS/JS, Chart.js, LightweightCharts
- **数据源：** Alpaca Markets, Yahoo Finance, TradingView, Google News, Wikipedia
- **LLM：** KOPI AI API (kopiaiagent.com)
- **设计：** 咖啡金主题 (#6F4E37 / #C9A84C)

## 📄 License

MIT

---

Built with ☕ by [KOPI AI](https://kopiaiagent.com)
