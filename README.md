# Release Impact Analytics

Система сбора и первичного анализа данных о релизах программного обеспечения
и пользовательских обращениях (issues) на основе GitHub REST API.

Проект — первый этап дипломной работы
«Разработка аналитической системы оценки влияния обновлений программного
обеспечения на пользовательскую активность на основе методов статистического анализа».

| Этап | Тема | Содержание |
|------|------|------------|
| Курсовая №1 (этот репозиторий) | Разработка системы сбора и первичного анализа данных о релизах и пользовательских обращениях | сбор данных из GitHub API, хранение в локальной БД, описательная статистика, визуализация |
| Курсовая №2 | Разработка аналитического модуля оценки статистической значимости влияния обновлений ПО на пользовательскую активность | статистические тесты и проверка гипотез на данных из БД первого этапа |

## Быстрый старт

```powershell
pip install -r requirements.txt
python main.py
```

Команда загрузит данные репозитория `encode/httpx` в локальную базу
`data/github_activity.db` и сформирует отчёт `reports/report.txt`
и графики в `reports/figures/`.

## Команды

```powershell
python main.py run      [--repo owner/name] [--window 14]   # сбор + анализ (по умолчанию)
python main.py collect  [--repo owner/name] [--max-pages N] # только сбор в БД
python main.py analyze  [--repo owner/name] [--window 14] [--no-plots] [--output path]
python -m unittest -v                                       # тесты
```

Без токена GitHub API разрешает 60 запросов в час, этого хватает для репозитория
`encode/httpx` (~31 запрос). Для крупных репозиториев задайте персональный токен
(лимит 5000 запросов в час):

```powershell
$env:GITHUB_TOKEN = "ghp_..."
python main.py --repo pallets/flask
```

Если лимит закончился во время сбора, уже загруженные страницы остаются в базе,
а повторный запуск продолжает сбор с места остановки.
Команда `analyze` работает только с локальной базой и не обращается к сети.

## Архитектура

```
GitHub REST API --> github_client --> collector --> SQLite (database, schema.sql)
                                                           |
                                                           v
                                                        analysis --> report        --> reports/report.txt
                                                                 --> visualization --> reports/figures/*.png
```

| Модуль | Назначение |
|--------|------------|
| `release_analytics/github_client.py` | HTTP-клиент GitHub API: пагинация по заголовку `Link`, контроль лимитов, повторы при сетевых ошибках |
| `release_analytics/collector.py` | Загрузка репозитория, релизов и обращений; журнал запусков, возобновляемый сбор |
| `release_analytics/database.py`, `schema.sql` | Схема и операции с локальной БД (идемпотентный upsert) |
| `release_analytics/analysis.py` | Первичный анализ: описательная статистика, временные ряды, окна «до/после» релиза |
| `release_analytics/report.py` | Текстовый отчёт |
| `release_analytics/visualization.py` | Графики (matplotlib) |
| `main.py` | Интерфейс командной строки |

### Используемые методы GitHub API

Документация: <https://docs.github.com/en/rest>

- [`GET /repos/{owner}/{repo}`](https://docs.github.com/en/rest/repos/repos#get-a-repository) — сведения о репозитории;
- [`GET /repos/{owner}/{repo}/releases`](https://docs.github.com/en/rest/releases/releases#list-releases) — релизы;
- [`GET /repos/{owner}/{repo}/issues`](https://docs.github.com/en/rest/issues/issues#list-repository-issues) — обращения и pull requests
  (`state=all`, `sort=updated`, `direction=asc`, `since` — для продолжения сбора).

## База данных

Выбрана **SQLite**: встроена в Python, хранится в одном локальном файле, не требует
установки сервера, поддерживает SQL, внешние ключи, индексы и представления.
Файл базы можно открыть в [DB Browser for SQLite](https://sqlitebrowser.org/) или DBeaver.

| Таблица | Содержание |
|---------|------------|
| `repositories` | анализируемые репозитории |
| `releases` | релизы: тег, дата публикации, признак pre-release |
| `issues` | обращения и pull requests (флаг `is_pull_request`), даты создания/закрытия, роль автора |
| `labels`, `issue_labels` | метки обращений (связь многие-ко-многим) |
| `collection_runs` | журнал запусков сбора: статус, количество записей и запросов |

Представления: `v_user_issues` (только обращения, без PR) и `v_stable_releases`.

Пример запроса — число обращений по месяцам:

```sql
SELECT substr(created_at, 1, 7) AS month, COUNT(*) AS issues
FROM v_user_issues
GROUP BY month
ORDER BY month;
```

## Содержание отчёта

1. Общая характеристика набора данных.
2. Релизы: интервалы между выпусками, типы изменений по SemVer (major/minor/patch).
3. Динамика релизов, обращений и pull requests по годам.
4. Помесячная активность пользователей, корреляция числа релизов и обращений.
5. Обработка обращений: время закрытия, причины закрытия, роли авторов, метки.
6. Число обращений в окне ±N дней вокруг каждого стабильного релиза — в целом,
   без пересекающихся окон и по типам релизов.
7. Проверки качества данных.
8. Выводы первичного анализа.

Результаты раздела 6 — исходные данные для проверки статистических гипотез
на втором этапе работы.
