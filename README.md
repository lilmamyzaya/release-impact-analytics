# release-impact-analytics

Курсовая работа №1: «Разработка системы сбора и первичного анализа данных о релизах и пользовательских обращениях».

Программа скачивает через GitHub API релизы и issues репозитория, складывает их в локальную базу SQLite и строит по ним отчёт: сколько обращений пользователи создают до и после выхода новой версии, как часто выходят релизы, как быстро закрываются обращения и т.д.

По умолчанию анализируется репозиторий [microsoft/PowerToys](https://github.com/microsoft/PowerToys). Другой репозиторий можно указать через `--repo`.

## Установка и запуск

Нужен Python 3.10 или новее.

```
pip install -r requirements.txt
python main.py
```

Без токена GitHub даёт только 60 запросов в час, а для PowerToys нужно примерно 550. Поэтому перед запуском нужно либо войти через GitHub CLI (`gh auth login`), либо задать токен:

```
$env:GITHUB_TOKEN = "ваш_токен"
```

После запуска появятся:

- `data/github_activity.db` — база с данными;
- `reports/report.txt` — отчёт;
- `reports/figures/` — графики.

Если сбор прервался, при повторном запуске он продолжится с того места, где остановился.

Отдельные команды:

```
python main.py collect --repo encode/httpx   # только скачать данные
python main.py analyze --window 7            # только построить отчёт по базе (окно 7 дней)
python -m unittest -v                        # тесты
```

## Структура

```
main.py                         запуск из командной строки
release_analytics/
    github_client.py            запросы к GitHub API
    collector.py                сбор данных в базу
    database.py, schema.sql     работа с SQLite
    analysis.py                 расчёт статистики
    report.py                   текстовый отчёт
    visualization.py            графики
tests/                          тесты
```

## Данные

Используются три метода GitHub REST API ([документация](https://docs.github.com/en/rest)):

- `GET /repos/{owner}/{repo}` — информация о репозитории;
- `GET /repos/{owner}/{repo}/releases` — релизы, из них берётся дата выхода версии (`published_at`);
- `GET /repos/{owner}/{repo}/issues` — обращения. Этот метод возвращает ещё и pull requests, в базе они помечаются отдельно и в анализ обращений не входят.

Pre-release версии в базу сохраняются, но при сравнении «до/после» не учитываются.

Таблицы в базе:

- `repositories` — репозитории;
- `releases` — релизы;
- `issues` — обращения и pull requests;
- `labels`, `issue_labels` — метки обращений;
- `collection_runs` — история запусков сбора.

Базу можно открыть в DBeaver или DB Browser for SQLite. Например, количество обращений по месяцам:

```sql
SELECT substr(created_at, 1, 7) AS month, COUNT(*)
FROM v_user_issues
GROUP BY month;
```

## Что есть в отчёте

1. Общие сведения о данных.
2. Релизы: интервалы между ними, сколько было мажорных, минорных и патч-версий.
3. Релизы, обращения и pull requests по годам.
4. Обращения по месяцам.
5. Время закрытия обращений, метки, кто создаёт обращения.
6. Количество обращений за 14 дней до и после каждого релиза.
7. Проверка качества данных.
8. Выводы.
