"""Формирование текстового отчёта по результатам первичного анализа."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Sequence

from .analysis import AnalysisResult, DescriptiveStats, WindowSummary

WIDTH = 78
TYPE_NAMES = {
    "major": "мажорные (X.0.0)",
    "minor": "минорные (x.Y.0)",
    "patch": "патчи (x.y.Z)",
    "initial": "первый релиз",
    "unknown": "без SemVer",
}


def _num(value: float | None, digits: int = 2) -> str:
    return "—" if value is None else f"{value:.{digits}f}"


def _pct(part: float, total: float) -> str:
    return f"{part / total * 100:.1f}%" if total else "—"


def _heading(title: str) -> list[str]:
    return ["", title.upper(), "-" * WIDTH]


def _table(headers: Sequence[str], rows: Sequence[Sequence[object]]) -> list[str]:
    cells = [[str(h) for h in headers]] + [[str(c) for c in row] for row in rows]
    widths = [max(len(row[i]) for row in cells) for i in range(len(headers))]

    def line(row: list[str]) -> str:
        return "  ".join(
            cell.ljust(w) if i == 0 else cell.rjust(w) for i, (cell, w) in enumerate(zip(row, widths))
        )

    return [line(cells[0]), line(["-" * w for w in widths])] + [line(r) for r in cells[1:]]


def _stats_block(title: str, stats: DescriptiveStats | None, unit: str = "") -> list[str]:
    if stats is None:
        return [f"{title}: нет данных"]
    suffix = f" {unit}" if unit else ""
    return [
        f"{title} (n = {stats.n}):",
        f"  среднее = {_num(stats.mean)}{suffix}, медиана = {_num(stats.median)}{suffix}, "
        f"ст. отклонение = {_num(stats.std)}{suffix}",
        f"  min = {_num(stats.minimum)}, Q1 = {_num(stats.q1)}, Q3 = {_num(stats.q3)}, "
        f"max = {_num(stats.maximum)}",
    ]


def _window_summary_lines(summary: WindowSummary, window_days: int) -> list[str]:
    if summary.n == 0:
        return ["  нет релизов с полным окном наблюдения"]
    return [
        f"  Релизов в выборке: {summary.n}",
        f"  Обращений за {window_days} дн. ДО релиза:    среднее {_num(summary.before.mean)}, "
        f"медиана {_num(summary.before.median)}, ст. откл. {_num(summary.before.std)}",
        f"  Обращений за {window_days} дн. ПОСЛЕ релиза: среднее {_num(summary.after.mean)}, "
        f"медиана {_num(summary.after.median)}, ст. откл. {_num(summary.after.std)}",
        f"  Разница (после - до): среднее {_num(summary.diff.mean)}, медиана {_num(summary.diff.median)}",
        f"  Рост / снижение / без изменений: {summary.increased} / {summary.decreased} / "
        f"{summary.unchanged}  (рост в {_pct(summary.increased, summary.n)} случаев)",
        f"  Среднее относительное изменение (по релизам с ненулевым «до»): "
        f"{_num(summary.mean_change_pct, 1)}%",
    ]


def render_report(result: AnalysisResult, figures: Sequence[Path] = ()) -> str:
    repo = result.repo
    stable = result.stable_releases
    lines = [
        "=" * WIDTH,
        "ПЕРВИЧНЫЙ АНАЛИЗ ДАННЫХ О РЕЛИЗАХ И ПОЛЬЗОВАТЕЛЬСКИХ ОБРАЩЕНИЯХ".center(WIDTH),
        "=" * WIDTH,
        f"Репозиторий:        {repo['full_name']} ({repo.get('html_url') or ''})",
        f"Описание:           {repo.get('description') or '—'}",
        f"Язык / звёзды:      {repo.get('language') or '—'} / {repo.get('stars', 0)}",
        f"Источник данных:    GitHub REST API, локальная база SQLite",
        f"Данные собраны:     {result.collected_at or '—'} (UTC)"
        + (" (сбор не завершён)" if result.collection_status == "partial" else ""),
        f"Отчёт сформирован:  {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        f"Период наблюдения:  {result.period_start:%Y-%m-%d} — {result.period_end:%Y-%m-%d} "
        f"({len(result.months)} мес.)",
    ]

    lines += _heading("1. Общая характеристика набора данных")
    total = result.user_issues + result.pull_requests
    lines += _table(
        ["Показатель", "Значение"],
        [
            ["Релизов всего (без черновиков)", len(result.releases)],
            ["  из них стабильных", len(stable)],
            ["  из них pre-release", len(result.releases) - len(stable)],
            ["Записей /issues всего", total],
            ["  пользовательских обращений (issues)", result.user_issues],
            ["  pull requests", result.pull_requests],
            ["Открытых обращений", f"{result.open_issues} ({_pct(result.open_issues, result.user_issues)})"],
            ["Закрытых обращений", f"{result.closed_issues} ({_pct(result.closed_issues, result.user_issues)})"],
        ],
    )

    lines += _heading("2. Релизы")
    if stable:
        lines.append(f"Первый стабильный релиз: {stable[0].tag} ({stable[0].published_at:%Y-%m-%d})")
        lines.append(f"Последний стабильный релиз: {stable[-1].tag} ({stable[-1].published_at:%Y-%m-%d})")
    lines += _stats_block("Интервал между стабильными релизами", result.release_interval_stats, "дн.")
    lines.append("")
    lines.append("Распределение стабильных релизов по типу изменения (SemVer):")
    lines += _table(
        ["Тип", "Количество", "Доля"],
        [
            [TYPE_NAMES.get(t, t), n, _pct(n, len(stable))]
            for t, n in sorted(result.release_types.items(), key=lambda kv: -kv[1])
        ],
    )

    lines += _heading("3. Динамика по годам")
    lines += _table(
        ["Год", "Стабильных релизов", "Обращений", "Pull requests"], result.yearly
    )

    lines += _heading("4. Помесячная активность пользователей")
    lines += _stats_block("Число новых обращений в месяц", result.monthly_stats, "обр.")
    top_months = sorted(zip(result.months, result.monthly_issues), key=lambda kv: -kv[1])[:5]
    lines.append("")
    lines.append("Месяцы с наибольшим числом обращений:")
    releases_in_month = dict(zip(result.months, result.monthly_releases))
    lines += _table(
        ["Месяц", "Обращений", "Стабильных релизов"],
        [[m, n, releases_in_month[m]] for m, n in top_months],
    )
    lines.append("")
    lines.append(
        "Коэффициент корреляции Пирсона между числом релизов и числом обращений по месяцам: "
        f"r = {_num(result.monthly_correlation, 3)}"
    )

    lines += _heading("5. Обработка обращений")
    lines += _stats_block("Время от создания до закрытия обращения", result.resolution_stats, "дн.")
    lines.append(f"  90-й перцентиль: {_num(result.resolution_p90)} дн.")
    lines.append("")
    lines.append("Причина закрытия (state_reason):")
    lines += _table(
        ["Причина", "Количество", "Доля"],
        [[r, n, _pct(n, result.closed_issues)] for r, n in result.state_reasons],
    )
    lines.append("")
    lines.append("Связь автора обращения с репозиторием (author_association):")
    lines += _table(
        ["Роль", "Обращений", "Доля"],
        [[a, n, _pct(n, result.user_issues)] for a, n in result.associations],
    )
    lines.append("")
    lines.append(f"Доля обращений с хотя бы одной меткой: {result.labeled_share * 100:.1f}%")
    if result.top_labels:
        lines.append("Наиболее частые метки:")
        lines += _table(["Метка", "Обращений"], result.top_labels)

    lines += _heading(f"6. Обращения в окне ±{result.window_days} дней вокруг стабильных релизов")
    lines.append(
        f"Для каждого релиза подсчитано число новых обращений за {result.window_days} дн. до и после "
        "публикации. Релизы, окно которых выходит за период наблюдения, исключены."
    )
    lines.append("")
    lines.append("Все релизы:")
    lines += _window_summary_lines(result.window_summary, result.window_days)
    lines.append("")
    lines.append("Только релизы без пересечения окон с соседними релизами:")
    lines += _window_summary_lines(result.window_summary_isolated, result.window_days)
    lines.append("")
    lines.append("По типу релиза:")
    lines += _table(
        ["Тип", "n", "Ср. до", "Ср. после", "Ср. разница", "Доля роста"],
        [
            [
                TYPE_NAMES.get(t, t), s.n, _num(s.before.mean), _num(s.after.mean),
                _num(s.diff.mean), _pct(s.increased, s.n),
            ]
            for t, s in result.window_summary_by_type.items()
        ],
    )
    lines.append("")
    lines.append("Последние 15 релизов (* — окно пересекается с соседним релизом):")
    lines += _table(
        ["Релиз", "Дата", "Тип", "До", "После", "Разница", "Изм., %"],
        [
            [
                w.release.tag + ("*" if w.overlaps else ""),
                f"{w.release.published_at:%Y-%m-%d}",
                w.release.change_type,
                w.before,
                w.after,
                f"{w.diff:+d}",
                _num(w.change_pct, 1),
            ]
            for w in result.windows[-15:]
        ],
    )

    lines += _heading("7. Качество данных")
    lines += _table(["Проверка", "Записей"], list(result.data_quality.items()))

    lines += _heading("8. Выводы первичного анализа")
    lines += _conclusions(result)

    if figures:
        lines += _heading("Графики")
        lines += [f"  {p}" for p in figures]

    lines += ["", "=" * WIDTH]
    return "\n".join(lines) + "\n"


def _conclusions(result: AnalysisResult) -> list[str]:
    out = []
    n = 1

    def add(text: str) -> None:
        nonlocal n
        out.append(f"{n}. {text}")
        n += 1

    if result.release_interval_stats:
        s = result.release_interval_stats
        add(
            f"Стабильные релизы выходят в среднем раз в {s.mean:.0f} дн. (медиана {s.median:.0f} дн.); "
            f"большой разброс (ст. откл. {s.std:.0f} дн.) говорит о неравномерном графике выпусков."
            if s.std > s.mean / 2
            else f"Стабильные релизы выходят достаточно регулярно: в среднем раз в {s.mean:.0f} дн. "
            f"(медиана {s.median:.0f} дн.)."
        )
    if result.monthly_stats:
        s = result.monthly_stats
        add(
            f"В среднем пользователи создают {s.mean:.1f} обращений в месяц (медиана {s.median:.0f}); "
            f"коэффициент вариации {s.std / s.mean * 100:.0f}%."
        )
    if result.resolution_stats:
        s = result.resolution_stats
        add(
            f"Медианное время закрытия обращения — {s.median:.1f} дн., тогда как среднее — {s.mean:.1f} дн.: "
            "распределение сильно скошено вправо, небольшая часть обращений остаётся открытой очень долго."
        )
    w = result.window_summary
    if w.n:
        direction = "больше" if w.diff.mean > 0 else "меньше" if w.diff.mean < 0 else "столько же"
        add(
            f"После стабильного релиза за {result.window_days} дн. в среднем создаётся "
            f"{w.after.mean:.2f} обращений против {w.before.mean:.2f} до релиза, т.е. {direction} "
            f"(средняя разница {w.diff.mean:+.2f}); рост наблюдается в {w.increased} из {w.n} релизов."
        )
        if result.window_summary_by_type:
            best = max(result.window_summary_by_type.items(), key=lambda kv: kv[1].diff.mean)
            add(
                f"Наибольший средний прирост обращений после релиза — у категории «{TYPE_NAMES.get(best[0], best[0])}» "
                f"({best[1].diff.mean:+.2f} при n = {best[1].n})."
            )
    if result.monthly_correlation is not None:
        r = result.monthly_correlation
        strength = "слабая" if abs(r) < 0.3 else "умеренная" if abs(r) < 0.7 else "сильная"
        add(f"Связь между числом релизов и обращений по месяцам {strength} (r = {r:.3f}).")
    add(
        "Полученные различия являются описательными. Проверка их статистической значимости "
        "(парные тесты, анализ временных рядов, контроль сезонности) — задача второго этапа работы."
    )
    return out


def write_report(text: str, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path
