"""Strict CSV format for adding options to existing products."""
import csv
import hashlib
import io
import re
from decimal import Decimal

HEADERS = (
    "product_slug", "product_name", "option_code", "color", "color_hex",
    "material", "size", "price_override", "stock_quantity", "is_active",
)
OPTIONAL_HEADER = "product_sku"
MAX_BYTES = 512 * 1024
MAX_ROWS = 100
MAX_PRODUCTS = 30
MATERIALS = ("pla", "pla_plus", "petg", "abs", "tpu", "asa", "other")


class VariantImportError(ValueError):
    pass


def fail(line, message):
    raise VariantImportError(f"Row {line}: {message}")


def read_rows(raw):
    if not raw or len(raw) > MAX_BYTES:
        raise VariantImportError("Select a non-empty CSV, maximum 512 KB.")
    try:
        data = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise VariantImportError("Save the file as CSV UTF-8.") from None
    if "\x00" in data:
        raise VariantImportError("CSV contains an invalid null character.")
    try:
        reader = csv.reader(io.StringIO(data, newline=""), strict=True)
        headers = next(reader, None)
        if headers not in (list(HEADERS), list(HEADERS) + [OPTIONAL_HEADER]):
            raise VariantImportError("CSV headers do not match the existing-product variant template.")
        rows = []
        codes = set()
        products = set()
        for values in reader:
            line = reader.line_num
            if not values or not any(value.strip() for value in values):
                continue
            if len(values) != len(headers):
                fail(line, "Incorrect number of columns.")
            if len(rows) == MAX_ROWS:
                fail(line, f"Maximum {MAX_ROWS} variant rows per batch.")
            row = dict(zip(headers, (value.strip() for value in values)))
            for field, limit in (
                ("product_slug", 220), ("product_name", 200), ("product_sku", 50),
                ("color", 50), ("size", 50),
            ):
                value = row.get(field, "")
                if len(value) > limit or any(ord(c) < 32 or ord(c) == 127 for c in value):
                    fail(line, f"Invalid {field} (maximum {limit} characters, no control characters).")
            if not row["product_slug"] or not row["product_name"]:
                fail(line, "Product slug and exact product name are required.")
            code = row["option_code"].upper()
            if not re.fullmatch(r"[A-Z0-9][A-Z0-9-]{0,19}", code):
                fail(line, "Option code must contain 1-20 letters, numbers or hyphens.")
            key = (row["product_slug"].casefold(), code)
            if key in codes:
                fail(line, "Duplicate product/option code in this file.")
            codes.add(key)
            products.add(row["product_slug"].casefold())
            if len(products) > MAX_PRODUCTS:
                fail(line, f"Maximum {MAX_PRODUCTS} products per batch.")
            row["option_code"] = code
            row["color_hex"] = row["color_hex"].upper()
            if row["color_hex"] and not re.fullmatch(r"#[0-9A-F]{6}", row["color_hex"]):
                fail(line, "Color hex must be #RRGGBB or blank.")
            if row["color_hex"] and not row["color"]:
                fail(line, "Enter a color name with its hex value.")
            row["material"] = row["material"].lower()
            if row["material"] not in (*MATERIALS, "auto"):
                fail(line, "Use a valid material code or auto.")
            price = row["price_override"]
            if price:
                if not re.fullmatch(r"[0-9]{1,10}(?:\.[0-9]{1,2})?", price) or Decimal(price) <= 0:
                    fail(line, "Price must be positive, up to 10 whole digits and 2 decimal places, or blank.")
                row["price_override"] = Decimal(price).quantize(Decimal("0.01"))
            else:
                row["price_override"] = None
            stock = row["stock_quantity"]
            if not re.fullmatch(r"[0-9]{1,9}", stock):
                fail(line, "Stock quantity must be an explicit non-negative whole number.")
            row["stock_quantity"] = int(stock)
            active = row["is_active"].lower()
            if active not in ("true", "false"):
                fail(line, "is_active must be true or false.")
            row["is_active"] = active == "true"
            row["line"] = line
            rows.append(row)
    except csv.Error as error:
        raise VariantImportError(f"Invalid CSV: {error}") from None
    if not rows:
        raise VariantImportError("The CSV contains no variant rows.")
    return rows


def variant_sku(product_sku, code):
    """A deterministic SKU, with a hash if truncation would be required."""
    full = f"{product_sku}-{code}".upper()
    if len(full) <= 60:
        return full
    digest = hashlib.sha256(full.encode("utf-8")).hexdigest()[:12].upper()
    return f"{full[:47]}-{digest}"
