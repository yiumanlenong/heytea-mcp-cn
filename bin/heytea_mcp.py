#!/usr/bin/env python3
"""喜茶（大陆版）配料/热量只读 MCP，零依赖手写 stdio JSON-RPC。

已实测（2026-12-23，匿名）：
- 配方大揭秘接口 go.heytea.com/api/service-content/openapi/
  qualityRevealPage/info/product?productId=<id> 不带任何登录信息
  直接返回明文：热量矩阵（状态/冰量/甜度组合的大卡、蛋白质、
  脂肪、反式脂肪）与配料项（标题 + 说明图）。
  带登录 cookie 反而返回加密数据，故本工具不带 cookie。
- 菜单静态文件 static-cos-menu.heytea.com/menu/<日期>/100/zh-CN_<哈希>.json
  匿名可读，含全部产品 id/名称/价格；但 URL 含日期与哈希，
  发现方式未验证，默认用 2026-12-23 实测 URL，可用环境变量
  HEYTEA_MENU_URL 覆盖（新品查不到时更新它）。

只读边界：不下单、不加购、不登录。
"""
from __future__ import annotations
import concurrent.futures, json, os, sys, urllib.request, urllib.error

MENU_URL = os.environ.get(
    "HEYTEA_MENU_URL",
    "https://static-cos-menu.heytea.com/menu/20261223/100/"
    "zh-CN_654c150fa5e032a6f962cebb7bb0d721_-1213397605.json")
REVEAL_URL = ("https://go.heytea.com/api/service-content/openapi/"
              "qualityRevealPage/info/product?productId=%s")
UA = "Mozilla/5.0"


class HeyteaError(Exception):
    pass


def fetch_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read().decode("utf-8", "replace"))
    except (OSError, ValueError) as e:
        raise HeyteaError(f"请求失败 {url.split('?')[0]}：{e}") from e


class Client:
    def __init__(self):
        self._products = None

    def products(self):
        if self._products is None:
            d = fetch_json(MENU_URL)
            items = []
            for cat in d.get("categories") or []:
                for p in cat.get("products") or []:
                    items.append({"id": p.get("id"), "name": p.get("name"),
                                  "category": cat.get("name"),
                                  "price": p.get("price"),
                                  "description": p.get("description")})
            self._products = items
        return self._products

    def search_products(self, keyword="", limit=20):
        kw = (keyword or "").strip()
        hits = [p for p in self.products()
                if not kw or kw in (p["name"] or "")]
        return {"keyword": kw, "total": len(hits),
                "products": hits[: int(limit)],
                "menu_url_date_note": "菜单为静态文件，URL 含日期/哈希，"
                "新品查不到时用 HEYTEA_MENU_URL 更新"}

    def discover_new_products(self, scan=120):
        """菜单静态文件会过期；产品编号递增，扫已知最大编号之后的新编号，
        配方接口有返回的即新品（2026-12-23 实测 10581 起已有菜单外新品）。
        只能发现带配方大揭秘页的产品，且拿不到价格。"""
        known = {p["id"] for p in self.products() if p["id"]}
        start = max(known) + 1 if known else 10000
        def probe(pid):
            try:
                d = fetch_json(REVEAL_URL % pid)
            except HeyteaError:
                return None
            if d.get("code") == 0 and (d.get("data") or {}).get("name"):
                return {"id": pid, "name": d["data"]["name"]}
            return None
        with concurrent.futures.ThreadPoolExecutor(8) as ex:
            found = [r for r in ex.map(probe, range(start, start + int(scan)))
                     if r]
        return {"scanned_from": start, "scanned": int(scan),
                "new_products": found,
                "note": "仅带配方大揭秘页的新品；价格需菜单更新后才有"}

    def get_ingredients_calories(self, product_id=None, name="",
                                state="", ice="", sweetness=""):
        if not product_id and name:
            hits = [p for p in self.products() if name in (p["name"] or "")]
            if not hits:
                raise HeyteaError(f"菜单里没找到含「{name}」的产品")
            product_id = hits[0]["id"]
        if not product_id:
            raise HeyteaError("需要 product_id 或 name")
        d = fetch_json(REVEAL_URL % product_id)
        if d.get("code") != 0 or not d.get("data"):
            raise HeyteaError(f"配方接口返回异常：code={d.get('code')} "
                              f"{d.get('message')}")
        data = d["data"]
        content = (data.get("config") or {}).get("qualityRevealPageContent") or {}
        ingredients, heat = [], None
        for img in content.get("imageList") or []:
            for zone in img.get("imageHotZoneList") or []:
                pop = zone.get("popupPicture") or {}
                if pop.get("title"):
                    ingredients.append({
                        "title": pop["title"],
                        "images": [i.get("url") for i in pop.get("imageList") or []]})
                if zone.get("heatCalculationModule"):
                    heat = zone["heatCalculationModule"]
        calories = []
        if heat:
            recipe = heat.get("recipe") or {}
            attr_name = {}
            groups = []
            for g in recipe.get("recipeAttributeGroupList") or []:
                opts = [a.get("name") for a in g.get("recipeAttributeList") or []]
                groups.append({"group": g.get("name"), "options": opts})
                for a in g.get("recipeAttributeList") or []:
                    attr_name[a.get("no")] = a.get("name")
            for v in recipe.get("recipeValueList") or []:
                calories.append({
                    "combination": [attr_name.get(c)
                                    for c in v.get("matchingConditionList") or []],
                    "kcal": v.get("heatQuantity"),
                    "protein_g": v.get("protein"),
                    "fat_g": v.get("fat"),
                    "trans_fat_g": v.get("transFat")})
            calories_groups = groups
        else:
            calories_groups = []
        wanted = [w for w in (state, ice, sweetness) if w]
        selected = [c for c in calories
                    if all(w in c["combination"] for w in wanted)] if wanted else []
        base_price = next((p["price"] for p in self.products()
                           if p["id"] == product_id), None)
        return {"product_id": product_id, "name": data.get("name"),
                "base_price": base_price,
                "price_note": "状态/冰量/甜度不加价（2026-12-23 实测选项价均为0）；"
                              "加料等额外选项另收费，不在此价内",
                "selected_combination": wanted or None,
                "selected_calories": selected,
                "product_ids": data.get("productIds"),
                "ingredients": ingredients,
                "calorie_option_groups": calories_groups,
                "calories": calories,
                "note": "配料详细说明为图片；热量按组合查表，单位大卡"}


TOOLS = [
    {"name": "search_products",
     "description": "按关键词搜喜茶菜单产品（名称/价格/分类），拿到 product_id",
     "inputSchema": {"type": "object", "properties": {
         "keyword": {"type": "string"}, "limit": {"type": "integer", "default": 20}}}},
    {"name": "discover_new_products",
     "description": "扫产品编号发现菜单静态文件之外的新品（带配方页的）",
     "inputSchema": {"type": "object", "properties": {
         "scan": {"type": "integer", "default": 120}}}},
    {"name": "get_ingredients_calories",
     "description": "查某款喜茶的配料项与热量矩阵（按状态/冰量/甜度组合），传 product_id 或 name",
     "inputSchema": {"type": "object", "properties": {
         "product_id": {"type": "integer"}, "name": {"type": "string"},
         "state": {"type": "string", "description": "状态，如 冰沙/非冰沙"},
         "ice": {"type": "string", "description": "冰量，如 推荐/少冰/少少冰"},
         "sweetness": {"type": "string",
                       "description": "甜度，如 不另外加糖/少少少甜/少少甜/少甜"}}}},
]


def main():
    client = Client()
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        method, mid = msg.get("method"), msg.get("id")
        if method == "initialize":
            result = {"protocolVersion": "2024-11-05",
                      "capabilities": {"tools": {}},
                      "serverInfo": {"name": "heytea-mcp-cn", "version": "0.1.0"}}
        elif method == "tools/list":
            result = {"tools": TOOLS}
        elif method == "tools/call":
            params = msg.get("params") or {}
            name, args = params.get("name"), params.get("arguments") or {}
            try:
                fn = getattr(client, name)
                out = fn(**{k: v for k, v in args.items()
                            if k in ("keyword", "limit", "product_id", "name", "scan",
                            "state", "ice", "sweetness")})
                result = {"content": [{"type": "text",
                          "text": json.dumps(out, ensure_ascii=False)}]}
            except Exception as e:  # noqa: BLE001
                result = {"isError": True, "content": [{"type": "text",
                          "text": str(e)}]}
        elif method and method.startswith("notifications/"):
            continue
        else:
            result = {}
        if mid is not None:
            sys.stdout.write(json.dumps(
                {"jsonrpc": "2.0", "id": mid, "result": result},
                ensure_ascii=False) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
