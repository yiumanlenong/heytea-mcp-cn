# heytea-mcp-cn（喜茶大陆版配料/热量只读 MCP，非官方）

让 AI 助手通过 MCP（模型上下文协议，Model Context Protocol）只读查询
喜茶（中国大陆版）产品的配料与热量。

**已实测（2026-12-23，匿名）**：「配方大揭秘」接口
`go.heytea.com/api/service-content/openapi/qualityRevealPage/info/product?productId=<id>`
不带任何登录信息直接返回明文，含热量矩阵（状态/冰量/甜度组合的
大卡、蛋白质、脂肪、反式脂肪）与配料项（标题 + 说明图）。
带登录 cookie 反而返回加密数据，本工具不带 cookie、不登录。

菜单静态文件 `static-cos-menu.heytea.com/menu/<日期>/100/zh-CN_<哈希>.json`
匿名可读，含全部产品 id/名称/价格；URL 含日期与哈希，发现方式
未验证，默认用 2026-12-23 实测 URL，新品查不到时用环境变量
`HEYTEA_MENU_URL` 更新。

## 工具

| 工具 | 说明 |
|---|---|
| `search_products` | 按关键词搜菜单产品，拿到 product_id |
| `get_ingredients_calories` | 配料项 + 热量矩阵，传 product_id 或 name，可按状态/冰量/甜度选组合 |
| `discover_new_products` | 扫产品编号发现菜单文件之外的新品（带配方页的，无价格） |

## 安装与启动

需要 Python 3.10+，零依赖，手写 stdio JSON-RPC。

```bash
git clone https://github.com/yiumanlenong/heytea-mcp-cn.git
cd heytea-mcp-cn
python3 bin/heytea_mcp.py
```

## 说明与限制

- 配料详细说明是图片，工具返回配料标题与图片地址。
- 不是每款产品都有配方大揭秘页；没有时接口返回异常，工具如实报错。
- 菜单地址下发在加密通道里，无法自动更新；新品靠编号扫描发现
  （产品编号递增，2026-12-23 实测菜单外已有 10582 起新品）。
- 只读：不下单、不加购、不登录。请控制请求频率。

## 许可证

MIT。非喜茶官方产品；接口为公开前端资源逆向，可能随官方改版失效。
