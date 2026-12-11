"""Fictional goals-system exports for tests.

The header is the goals system's export template (sheet "Цели", columns A…BQ),
copied header by header. Every value below is made up.
"""
from __future__ import annotations

from io import BytesIO

from openpyxl import Workbook

TEMPLATE_HEADER = [
    "Номер цели", "Технический код участника", "Табельный Номер", "ФИО", "Компания",
    "Должность", "Подразделение 1 уровня", "Подразделение 2 уровня",
    "Подразделение 3 уровня", "Подразделение 4 уровня", "Подразделение 5 уровня",
    "Трайб", "Кластер", "Команда", "Agile роль", "Тип цели", "Признак цели KPI",
    "Роль в цели", "Название цели", "Описание цели", "Теги цели", "Дата начала цели",
    "Дата выполнения цели", "Признак годовой цели", "Открытая или скрытая",
    "Статус согласования цели", "Вес цели Q1", "Вес цели Q2", "Вес цели Q3",
    "Вес цели Q4", "Вес цели Y", "Прогресс цели в периоде (расчетный)",
    "Прогресс цели в периоде (ручной)", "ID KP", "Тип КР", "Автоматический КР",
    "Технический код владельца КР", "ФИО владельца КР", "Название КР", "Описание КР",
    "Теги КР", "Дата выполнения КР", "Признак годового КР", "Период выполнения КР",
    "Прогресс КР", "Вес КР", "Название продукта", "ID продукта",
    "Единица изменения МКР или KPI", "Тип шкалы МКР", "Начальное значение МКР",
    "Целевое значение МКР или KPI", "Фактическое значение МКР или KPI",
    "Дата факта МКР или KPI", "Комментарий к КР", "Дата комментария к КР",
    "ID инициативы", "Название инициативы", "Описание инициативы", "Теги инициативы",
    "Дата выполнения инициативы", "Период выполнения инициативы", "Прогресс инициативы",
    "ID инициативы МИ", "Минимум (KPI)", "Прогресс для минимума (KPI)", "Максимум (KPI)",
    "Прогресс для максимума (KPI)", "ID материала развития (для КР развития)",
]

# Short names for the columns tests set; anything else stays empty.
FIELDS = {
    "goal_no": "Номер цели", "code": "Технический код участника",
    "tab_no": "Табельный Номер", "person": "ФИО", "company": "Компания",
    "position": "Должность", "div1": "Подразделение 1 уровня",
    "goal": "Название цели", "goal_descr": "Описание цели",
    "start_date": "Дата начала цели", "end_date": "Дата выполнения цели",
    "status": "Статус согласования цели",
    "wq1": "Вес цели Q1", "wq2": "Вес цели Q2", "wq3": "Вес цели Q3",
    "wq4": "Вес цели Q4", "wy": "Вес цели Y",
    "goal_progress": "Прогресс цели в периоде (расчетный)",
    "goal_progress_manual": "Прогресс цели в периоде (ручной)",
    "kr_id": "ID KP", "kr_type": "Тип КР", "kr_owner": "ФИО владельца КР",
    "kr": "Название КР", "kr_descr": "Описание КР",
    "annual": "Признак годового КР", "period": "Период выполнения КР",
    "progress": "Прогресс КР", "kr_weight": "Вес КР",
    "product": "Название продукта", "product_id": "ID продукта",
    "unit": "Единица изменения МКР или KPI", "scale": "Тип шкалы МКР",
    "start": "Начальное значение МКР", "target": "Целевое значение МКР или KPI",
    "fact": "Фактическое значение МКР или KPI", "fact_date": "Дата факта МКР или KPI",
    "comment": "Комментарий к КР",
    "kpi_min": "Минимум (KPI)", "kpi_min_progress": "Прогресс для минимума (KPI)",
    "kpi_max": "Максимум (KPI)", "kpi_max_progress": "Прогресс для максимума (KPI)",
}

DEFAULTS = {
    "goal_no": "100", "code": "code-0001", "person": "Тестов Т.", "company": "Тест-Компания",
    "goal": "Рост выручки", "start_date": "01.01.2026", "end_date": "31.12.2026",
    "status": "согласована", "wq1": "50", "wq2": "50", "wq3": "0", "wq4": "0", "wy": "0",
    "goal_progress": "137", "kr_id": "9001", "kr_type": "метрический",
    "kr_owner": "Тестов Т.", "kr": "Выручка", "annual": "нет", "period": "Q1",
    "progress": "150", "kr_weight": "0", "product": "", "unit": "%",
    "scale": "больше - лучше", "start": "29", "target": "32", "fact": "35",
    "fact_date": "31.03.2026",
}


def export_row(**overrides) -> list:
    values = {**DEFAULTS, **overrides}
    unknown = set(values) - set(FIELDS)
    if unknown:
        raise KeyError("unknown export fields: %s" % sorted(unknown))
    by_header = {FIELDS[k]: v for k, v in values.items()}
    return [by_header.get(h, None) for h in TEMPLATE_HEADER]


def export_xlsx(rows: list[list], extra_sheet_first: bool = False,
                drop: tuple[str, ...] = ()) -> bytes:
    """`drop`: field names (keys of FIELDS) whose whole column is left out of the file."""
    if drop:
        keep = [i for i, h in enumerate(TEMPLATE_HEADER) if h not in {FIELDS[k] for k in drop}]
        header = [TEMPLATE_HEADER[i] for i in keep]
        rows = [[r[i] for i in keep] for r in rows]
    else:
        header = TEMPLATE_HEADER
    wb = Workbook()
    ws = wb.active
    if extra_sheet_first:
        ws.title = "Инструкция Изменение целей"
        ws.append(["Загрузка в режиме обновления нужна для того, чтобы внести изменения."])
        ws.append(["Пример заполненной таблицы по обновлению целей:"])
        ws.append(TEMPLATE_HEADER)
        ws.append(["описание"] * len(TEMPLATE_HEADER))
        ws = wb.create_sheet("Цели")
    else:
        ws.title = "Цели"
    ws.append(header)
    for r in rows:
        ws.append(r)
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()
