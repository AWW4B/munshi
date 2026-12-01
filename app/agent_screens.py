"""How each confirmed action is done on the desktop screens (see lib/operator.js).

Every step names a visible control; the last one waits for the screen's own sign of
success. The server never claims a step: the app reports back what happened.
"""


def _go(path):
    return {"go": path}


def _click(text, where="main", **more):
    return {"click": text, "in": where, **more}


def _fill(value, css="input", index=0, where="dialog"):
    return {"fill": value, "css": css, "index": index, "in": where}


def _pick(option, css="select", index=0, where="dialog"):
    return {"option": option, "css": css, "index": index, "in": where}


CLOSED = {"closed": True}


def _text(value):
    return value if isinstance(value, str) else f"{value:g}"


def steps(tool: str, payload: dict, show: dict) -> list:
    """``show`` holds the names the screens list things by."""
    number = "input[type=number]"
    if tool == "add_expense":
        return [_go("/expenses"), _click("Add expense"), _fill(payload["category"], index=0),
                _fill(_text(payload["amount"]), number), _click("Save", "dialog"), CLOSED]
    if tool == "adjust_stock":
        done = [_go("/stock")]
        for change, said in zip(payload["changes"], show["changes"]):
            done += [_click("Adjust stock"), _pick(change["product_id"]), _fill(_text(change["qty"]), number),
                     _fill(change["reason"], "input:not([type=number])"), _click("Apply", "dialog"),
                     {**CLOSED, "note": said}]
        return done
    if tool in ("add_customer", "add_supplier"):
        path = "/customers" if tool == "add_customer" else "/suppliers"
        phone = [_fill(payload["phone"], index=1)] if payload.get("phone") else []
        add = "Add customer" if tool == "add_customer" else "Add supplier"
        return [_go(path), _click(add), _fill(payload["name"]), *phone, _click("Save", "dialog"), CLOSED]
    if tool == "add_product":
        done = [_go("/products"), _click("Add product"), _fill(payload["name"]),
                _fill(_text(payload["sale_price"]), number, 1)]
        if "cost_price" in payload:
            done.append(_fill(_text(payload["cost_price"]), number, 0))
        if "stock_qty" in payload:
            done.append(_fill(_text(payload["stock_qty"]), f"{number}:not([disabled])", 3))
        return [*done, _click("Save", "dialog"), CLOSED]
    if tool == "set_price":
        return [_go("/products"), _fill(show["product"], "input[aria-label^=Search]", where="main"),
                _click(show["product"], row=show["product"]), _fill(_text(payload["sale_price"]), number, 1),
                _click("Save", "dialog"), CLOSED]
    if tool == "record_payment":
        return [_go("/customers"), _fill(show["customer"], "input[aria-label^=Search]", where="main"),
                _click(show["customer"], row=show["customer"]),
                _fill(_text(payload["amount"]), "input[aria-label='Amount received']"),
                _pick(payload["method"], "select[aria-label='Payment method']"),
                _click("Receive payment", "dialog"), {"expect": "Payment recorded"}]
    if tool == "create_sale":
        done = [_go("/pos")]
        for line in show["lines"]:
            done.append({"tile": line["name"], "in": "main"})
            done.append(_fill(_text(line["qty"]), f"input[aria-label=\"Quantity for {line['name']}\"]", where="main"))
        if payload.get("customer_id"):
            done.append(_pick(payload["customer_id"], "select[aria-label=Customer]", where="main"))
        done.append(_click("Charge", prefix=True))
        if not payload["payments"]:
            done.append(_click("All on udhaar", "dialog"))
        return [*done, _click("Complete sale", "dialog"), {"expect": "Sale INV-"}]
    if tool == "record_purchase":
        item = payload["items"][0]
        supplier = [_pick(payload["supplier_id"], index=1)] if payload.get("supplier_id") else []
        return [_go("/purchases"), _click("Record purchase"), _pick(item["product_id"]), *supplier,
                _fill(_text(item["qty"]), number, 0), _fill(_text(item["cost_price"]), number, 1),
                _click("Save", "dialog"), CLOSED]
    if tool == "create_list":
        done = [_go("/builder"), _click("New list"), _fill(payload["name"])]
        for index, field in enumerate(payload["fields"]):
            if index:
                done.append(_click("+ Add field", "dialog"))
            done.append(_fill(field["name"], "input[placeholder='Field name']", index))
        return [*done, _click("Create list", "dialog"), CLOSED]
    raise ValueError(tool)
