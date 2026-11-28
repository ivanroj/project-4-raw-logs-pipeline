<div align="center">

# Пайплайн сырых event-логов

**Форк Sepolia → `cast logs` → JSON → декодирование по ABI на Python → CSV, сводка и дашборд**

[![tests](https://github.com/ivanroj/project-4-raw-logs-pipeline/actions/workflows/tests.yml/badge.svg)](https://github.com/ivanroj/project-4-raw-logs-pipeline/actions/workflows/tests.yml)
[![pipeline](https://github.com/ivanroj/project-4-raw-logs-pipeline/actions/workflows/pipeline.yml/badge.svg)](https://github.com/ivanroj/project-4-raw-logs-pipeline/actions/workflows/pipeline.yml)
![Python](https://img.shields.io/badge/Python-3.8%20--%203.15-3776AB?logo=python&logoColor=white)
![Foundry](https://img.shields.io/badge/Foundry-1.10.1-orange)
![Dependencies](https://img.shields.io/badge/dependencies-stdlib%20only-success)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

[**Открыть дашборд**](https://ivanroj.github.io/project-4-raw-logs-pipeline/) ·
[**Видео: запуск с нуля**](https://ivanroj.github.io/project-4-raw-logs-pipeline/demo.mp4) ·
[Быстрый старт](#3-быстрый-старт) ·
[Результаты](#7-результаты) ·
[Проверки](#8-проверка-корректности)

<img src="docs/demo.gif" width="880" alt="Запись терминала: git clone, проверка окружения, запуск пайплайна, тесты">

</div>

Учебный проект № 4 из серии «проекты на форке Sepolia через Foundry/Anvil»: извлечение и декодирование сырых event-логов.

<details>
<summary>English summary</summary>

A small data pipeline for on-chain event logs. It forks the Sepolia testnet with Anvil, pulls the raw logs of the
WETH9 contract for 5,000 blocks with `cast logs`, decodes them by ABI with a dependency-free Python script
(including a pure-Python Keccak-256), and produces a CSV table, summary figures and a self-contained HTML dashboard.
The result is verified against the chain state: the ETH balance of the contract and `balanceOf` of the most active
addresses must change exactly as the decoded rows say. One command runs everything, and a re-run reproduces the
committed files byte for byte on Linux, macOS and Windows (checked in CI). The documentation below is in Russian.

</details>

## Содержание

1. [Что это и зачем](#1-что-это-и-зачем)
2. [Схема пайплайна](#2-схема-пайплайна)
3. [Быстрый старт](#3-быстрый-старт)
4. [Параметры](#4-параметры)
5. [Данные](#5-данные)
6. [Как устроено декодирование](#6-как-устроено-декодирование)
7. [Результаты](#7-результаты)
8. [Проверка корректности](#8-проверка-корректности)
9. [Ограничения и подводные камни](#9-ограничения-и-подводные-камни)
10. [Что можно сделать дальше](#10-что-можно-сделать-дальше)

## 1. Что это и зачем

Пайплайн забирает сырые логи контракта из форка сети Sepolia, сохраняет их в JSON в том виде, как их отдал узел, декодирует по ABI скриптом на чистом Python и собирает таблицу CSV, сводную аналитику и дашборд. Логи — основной способ узнать, что происходило внутри контракта, но в сыром виде это набор hex-строк. Проект показывает весь путь от «сырого» блокчейна до таблицы, по которой можно считать, и доказывает проверками, что по дороге ничего не потерялось.

**Из 3 588 сырых логов я собрал таблицу: 435 уникальных адресов, 4 типа событий. Вот топ-5 по частоте:**

| № | Адрес | Логов | Кто это |
|---|---|---|---|
| 1 | `0x3bFA4769FB09eefC5a80d6E87c3B9C650f7Ae48E` | 888 | контракт |
| 2 | `0x24a8bD32ee1bCfc6302407Bf46c5DF15DbD9a412` | 496 | контракт |
| 3 | `0xC9970147ebF1C6e2cB3369BBf413F740ce474457` | 496 | обычный адрес |
| 4 | `0x2020a21b3cfCBf076516b5499A34734c71f71598` | 371 | обычный адрес с делегированием EIP-7702 |
| 5 | `0x0A9d310d6f39b9f17fd8337f898C7fF77efa6a62` | 335 | контракт |

Пайплайн: anvil fork → `cast logs` (5 000 блоков) → JSON. Дальше Python-скрипт по `topics[0]` узнаёт событие, декодирует `topics[1]` и `topics[2]` как адреса, а `data` — как uint256. Результат — CSV с колонками `block`, `tx_hash`, `from`, `to`, `amount` и ещё четырьмя служебными.

Данные — контракт WETH9 (Wrapped Ether) в Sepolia, блоки 12 220 000…12 224 999 за 27 ноября 2026 года. Все цифры результатов в этом файле взяты из [`data/summary.json`](data/summary.json) и [`data/verify.json`](data/verify.json) и воспроизводятся одной командой.

Что есть в проекте:

- **Одна команда** запускает всё: форк, выгрузку, декодирование, проверки и сборку дашборда.
- **Только стандартная библиотека Python.** `pip install` не нужен, Keccak-256 написан в проекте.
- **Строгий декодер.** Лог, который не соответствует ABI, останавливает работу, а не пропускается молча.
- **Проверка по состоянию сети.** Таблица сверяется с балансами в блокчейне, а не только сама с собой.
- **Повторяемость.** Повторный запуск даёт те же файлы байт в байт на Windows, Linux и macOS.
- **Дашборд.** Одна HTML-страница без внешних зависимостей: графики, проверки и разбор каждого лога по байтам.

## 2. Схема пайплайна

```mermaid
flowchart LR
    A["Sepolia<br/>публичный RPC"] -->|"anvil --fork-url"| B["Anvil<br/>локальный форк"]
    B -->|"cast logs --json"| C[("raw_logs.json<br/>3 588 сырых логов")]
    C -->|"decode.py + ABI"| D[("decoded.csv<br/>summary.json")]
    B -.->|"балансы на двух блоках"| E{{"verify.py<br/>три проверки"}}
    D --> E
    E --> F[("verify.json")]
    D --> G["report.py"]
    F --> G
    G --> H["docs/index.html<br/>дашборд"]
```

| Шаг | Скрипт | Что делает | Что оставляет |
|---|---|---|---|
| 1 | `anvil` | поднимает локальный форк Sepolia на блоке 12 225 000 | узел на `http://127.0.0.1:8545` |
| 2 | [`fetch_logs.sh`](scripts/fetch_logs.sh) | `cast logs --json` за диапазон блоков | `data/raw_logs.json` |
| 3 | [`decode.py`](scripts/decode.py) | по ABI превращает `topics` и `data` в колонки | `data/decoded.csv`, `data/summary.json` |
| 4 | [`verify.py`](scripts/verify.py) | сверяет таблицу с состоянием сети и с `cast` | `data/verify.json` |
| 5 | [`report.py`](scripts/report.py) | собирает дашборд и графики | `docs/index.html`, `docs/img/*.svg` |

Всю цепочку запускает [`scripts/run_pipeline.sh`](scripts/run_pipeline.sh). Что лежит в репозитории:

```text
project-4-raw-logs-pipeline/
├── foundry.toml              алиасы RPC для ручной работы с cast (Solidity-кода в проекте нет)
├── config.env                все параметры запуска
├── abi/weth9.events.json     ABI четырёх событий WETH9
├── scripts/
│   ├── run_pipeline.sh       всё одной командой
│   ├── check_env.sh          проверка окружения перед первым запуском
│   ├── fetch_logs.sh         cast logs → data/raw_logs.json
│   ├── decode.py             декодирование по ABI → decoded.csv и summary.json
│   ├── keccak.py             Keccak-256 на чистом Python
│   ├── verify.py             инварианты и сверка с cast → verify.json
│   ├── report.py             дашборд и графики
│   ├── dashboard/            части страницы дашборда: page.html, style.css, core.js, app.js
│   ├── sql_examples.py       примеры SQL-запросов к SQLite-версии таблицы
│   └── common.sh             общие функции bash-скриптов
├── tests/                    80 тестов, работают без сети
├── data/
│   ├── raw_logs.json         сырые логи
│   ├── decoded.csv           таблица
│   ├── summary.json          сводка
│   └── verify.json           результаты проверок
├── docs/                     дашборд (GitHub Pages), графики, демо-видео
├── tools/record_demo.py      запись демо-видео; к пайплайну не относится
└── .github/                  CI: тесты и полный прогон на трёх ОС; обновление действий CI
```

## 3. Быстрый старт

Что нужно установить:

- [Foundry](https://getfoundry.sh): команды `anvil` и `cast`. Данные в репозитории получены на версии 1.10.1.
- Python 3.8 или новее. Нужна только стандартная библиотека, `pip install` не требуется.
- bash. На Windows это Git Bash из [Git for Windows](https://git-scm.com/download/win).
- Доступ в интернет к публичному RPC сети Sepolia. Ключи и регистрация не нужны.

Три команды:

```bash
git clone https://github.com/ivanroj/project-4-raw-logs-pipeline.git
cd project-4-raw-logs-pipeline
bash scripts/run_pipeline.sh
```

Скрипт сам поднимает Anvil, выгружает логи, декодирует их, проверяет результат, останавливает Anvil и собирает дашборд. Это занимает 10–15 секунд. Успешный запуск выглядит так (блок проверок сокращён, целиком он приведён в разделе 8):

```text
[pipeline] contract 0xfFf9976782d46CC05630D1f6eBAb18b2324d6B14, blocks 12220000..12224999
[pipeline] starting Anvil: fork of sepolia.gateway.tenderly.co at block 12225000, port 8545
[fetch] contract 0xfFf9976782d46CC05630D1f6eBAb18b2324d6B14, blocks 12220000..12224999, node http://127.0.0.1:8545
[fetch] saved 3588 logs to data/raw_logs.json (2196315 bytes)
[decode] 3588 logs: Transfer 2254, Deposit 979, Approval 202, Withdrawal 153
[decode] 435 unique addresses, 2551 transactions, 2028 blocks with logs
[decode] saved data/decoded.csv and data/summary.json
[verify] 1/3 ETH held by the contract, wei
         ...
[verify] all checks passed, saved data/verify.json
[pipeline] Anvil stopped
[report] saved docs/index.html and 4 charts in docs/img
[report] open docs/index.html in a browser
[pipeline] done in 11s: data in data/ (raw_logs.json, decoded.csv, summary.json, verify.json)
```

Код возврата 0 означает, что все проверки сошлись. Повторный запуск даёт побайтно те же файлы, поэтому `git status` после него остаётся чистым. Дальше откройте дашборд: `start docs/index.html` в Git Bash, `open docs/index.html` в macOS, `xdg-open docs/index.html` в Linux. Или просто двойным щелчком по файлу.

Анимация в начале страницы — запись настоящего прогона от `git clone` до готовой таблицы: команды и их вывод не изменены, паузы длиннее секунды сокращены, подсветка добавлена при записи. В полной версии дальше открывается дашборд: [демо-видео](https://ivanroj.github.io/project-4-raw-logs-pipeline/demo.mp4), меньше двух минут. Файл лежит в [`docs/demo.mp4`](docs/demo.mp4).

### Пошаговый запуск с нуля

<details>
<summary><b>Windows</b></summary>

1. Установите [Git for Windows](https://git-scm.com/download/win). Вместе с ним ставится Git Bash, все команды ниже вводятся в нём.
2. Установите [Python](https://www.python.org/downloads/) и в установщике отметьте «Add python.exe to PATH». Проверка: `python --version`.
3. Установите Foundry. В Git Bash:
   ```bash
   curl -L https://foundry.paradigm.xyz | bash
   ```
   Закройте и снова откройте Git Bash, затем выполните `foundryup`. Проверка: `anvil --version` и `cast --version`.
4. Склонируйте проект и проверьте окружение:
   ```bash
   git clone https://github.com/ivanroj/project-4-raw-logs-pipeline.git
   cd project-4-raw-logs-pipeline
   bash scripts/check_env.sh
   ```
   В конце должно быть `[check] ready: bash scripts/run_pipeline.sh`.
5. Запустите пайплайн: `bash scripts/run_pipeline.sh`.

</details>

<details>
<summary><b>Linux и macOS</b></summary>

1. Git и Python 3 обычно уже установлены. Проверка: `git --version`, `python3 --version`.
2. Установите Foundry:
   ```bash
   curl -L https://foundry.paradigm.xyz | bash
   ```
   Откройте новый терминал и выполните `foundryup`.
3. Дальше те же команды: `git clone`, `cd`, `bash scripts/check_env.sh`, `bash scripts/run_pipeline.sh`.

На этих системах проект проверяется автоматически: при каждой отправке кода GitHub Actions запускает полный пайплайн на Ubuntu и macOS.

</details>

### Остальные команды

```bash
bash scripts/check_env.sh               # проверить Foundry, Python, порт и оба RPC, ничего не меняя
python -m unittest discover -s tests    # тесты, сеть не нужна
python scripts/report.py                # пересобрать дашборд из готовых данных, сеть не нужна
python scripts/decode.py --sqlite       # дополнительно собрать data/logs.sqlite
python scripts/sql_examples.py          # четыре SQL-запроса, сверенные со сводкой
```

Те же шаги можно пройти вручную, как в общей инструкции курса. В первом терминале:

```bash
export SEPOLIA_RPC_URL="https://sepolia.gateway.tenderly.co"
anvil --fork-url $SEPOLIA_RPC_URL --fork-block-number 12225000
```

Во втором:

```bash
bash scripts/fetch_logs.sh        # cast logs → data/raw_logs.json
python scripts/decode.py          # → data/decoded.csv, data/summary.json
python scripts/verify.py          # проверки → data/verify.json
python scripts/report.py          # → docs/index.html
cast block-number --rpc-url fork  # алиас fork из foundry.toml; ответ 12225000
```

Если на порту уже отвечает подходящий форк, `run_pipeline.sh` использует его и не останавливает.

### Если что-то пошло не так

Первым делом запустите `bash scripts/check_env.sh`: он покажет, чего не хватает.

| Что видно | Причина | Что делать |
|---|---|---|
| `cast not found: install Foundry` | Foundry не установлен | установить по шагам выше; папку `~/.foundry/bin` скрипты находят сами |
| `Python 3.8+ not found` | нет Python, или он вызывается другой командой | установить Python либо указать команду: `PYTHON=py bash scripts/run_pipeline.sh` |
| на Windows `python3` открывает Microsoft Store | `python3` там заглушка, а не Python | ничего: скрипты сначала пробуют `python` |
| `port 8545 BUSY` или `os error 10048` | порт занят другой программой | `ANVIL_PORT=8546 bash scripts/run_pipeline.sh` |
| `node at ... is not a usable fork` | на порту работает чужой узел, не форк Sepolia | остановить его или сменить `ANVIL_PORT` |
| `chain is not available on free plan` | в окружении осталась переменная `SEPOLIA_RPC_URL` из инструкции курса | ничего: пайплайн сам перейдёт на запасной RPC |
| `Anvil did not start`, оба RPC с пометкой `FAIL` | публичные RPC недоступны или изменили правила | вписать свой RPC в файл `config.local.env`: `SEPOLIA_RPC_URL=https://...` |
| `$'\r': command not found` | скрипт сохранён с переводами строк Windows (CRLF) | `git checkout -- scripts`; редактор должен сохранять LF, это задаёт `.editorconfig` |
| `docs/index.html shows another dataset` | запуск на другом контракте или диапазоне | ничего: такой дашборд кладётся рядом со своими данными, опубликованный не затирается |
| `MISMATCH` в выводе `verify.py` | таблица не сошлась с сетью | это настоящая ошибка: в декодере или в данных; код возврата будет ненулевым |

## 4. Параметры

Все параметры лежат в [`config.env`](config.env). В коде нет зашитых адресов и номеров блоков.

| Параметр | Значение | Смысл |
|---|---|---|
| `SEPOLIA_RPC_URL` | `https://sepolia.gateway.tenderly.co` | RPC настоящей сети Sepolia, от которого Anvil делает форк |
| `SEPOLIA_RPC_URL_FALLBACK` | `https://rpc.sepolia.ethpandaops.io` | запасной RPC |
| `CHAIN_ID` | `11155111` | ожидаемый chain id; защита от форка не той сети |
| `FORK_BLOCK` | `12225000` | блок, на котором Anvil делает форк; не ниже `TO_BLOCK` |
| `ANVIL_PORT` | `8545` | порт Anvil на `127.0.0.1` |
| `CONTRACT` | `0xfFf9976782d46CC05630D1f6eBAb18b2324d6B14` | контракт, чьи логи выгружаются |
| `FROM_BLOCK`, `TO_BLOCK` | `12220000`, `12224999` | диапазон блоков, обе границы включительно |
| `QUERY_SIZE` | `1000` | по сколько блоков `cast logs` запрашивает за один раз |
| `ABI_FILE` | `abi/weth9.events.json` | ABI событий контракта |
| `TOKEN_DECIMALS` | `18` | число знаков после запятой у токена |
| `FROM_PARAMS`, `TO_PARAMS`, `AMOUNT_PARAMS` | `src`, `dst,guy`, `wad` | имена параметров событий, которые попадают в колонки `from`, `to` и `amount` |
| `DATA_DIR` | `data` | папка для результатов |
| `REPORT_DIR` | `docs` | папка опубликованного дашборда, её раздаёт GitHub Pages |

Любой параметр можно переопределить. Приоритет такой: переменная окружения, затем файл `config.local.env`, затем `config.env`. Файл `config.local.env` внесён в `.gitignore`: в нём удобно держать приватный адрес RPC с ключом, чтобы он не попал в репозиторий.

Другой диапазон, результаты в отдельную папку:

```bash
TO_BLOCK=12220099 DATA_DIR=.tmp/first100 bash scripts/run_pipeline.sh
```

Другой контракт — ещё одна реализация WETH с теми же четырьмя событиями:

```bash
CONTRACT=0x7b79995e5f793A07Bc00c21412e50Ecae098E7f9 DATA_DIR=.tmp/second bash scripts/run_pipeline.sh
```

Результаты и дашборд такого запуска окажутся в указанной папке. Дашборд в `docs/` при этом не меняется: он обновляется только для того набора данных, который в нём уже показан. Заменить его можно командой `python scripts/report.py --publish`.

Чтобы выгрузить логи другого токена, нужны ABI его событий в папке `abi/`, путь к нему в `ABI_FILE`, значение `TOKEN_DECIMALS` и имена параметров в `FROM_PARAMS`, `TO_PARAMS`, `AMOUNT_PARAMS`. Для ERC-20 с именами из OpenZeppelin это `from,owner`, `to,spender` и `value`. Такая настройка проверена только юнит-тестом, на живом ERC-20 пайплайн не запускался. Декодер понимает параметры типов `address` и `uintN`. Первые две проверки в `verify.py` описывают учёт именно WETH, для обычного ERC-20 они не подойдут.

## 5. Данные

**Сеть.** Sepolia, тестовая сеть Ethereum, chain id 11155111.

**Контракт.** WETH9, «Wrapped Ether»: `0xfFf9976782d46CC05630D1f6eBAb18b2324d6B14`, 18 знаков после запятой. Контракт принимает ETH и начисляет столько же токенов WETH, а при обратном обмене сжигает токены и возвращает ETH. Он удобен для учебного пайплайна: это не прокси, и у него четыре события разной формы:

```solidity
event Approval(address indexed src, address indexed guy, uint wad);
event Transfer(address indexed src, address indexed dst, uint wad);
event Deposit(address indexed dst, uint wad);
event Withdrawal(address indexed src, uint wad);
```

**Блоки.** С 12 220 000 по 12 224 999 включительно, всего 5 000 блоков. Первый лог контракта в этом диапазоне записан 27.11.2026 в 00:41:48 UTC, последний — в 18:29:36 UTC. Блоки финализированы, поэтому результат не меняется от запуска к запуску. Форк делается на блоке 12 225 000.

**Сырой лог.** Файл `data/raw_logs.json` — это вывод `cast logs --json` как есть: массив из 3 588 объектов одной строкой, 2 196 315 байт. Первый объект, для чтения разбитый на строки:

```json
{
  "address": "0xfff9976782d46cc05630d1f6ebab18b2324d6b14",
  "topics": [
    "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef",
    "0x000000000000000000000000c9970147ebf1c6e2cb3369bbf413f740ce474457",
    "0x00000000000000000000000024a8bd32ee1bcfc6302407bf46c5df15dbd9a412"
  ],
  "data": "0x000000000000000000000000000000000000000000000000000e35fa931a0000",
  "blockHash": "0x94f89c97bab7536c4b696357dfcecd2f2ca31b94bfeb18ed69d718b473edd7a3",
  "blockNumber": "0xba766f",
  "blockTimestamp": "0x6b08d1cc",
  "transactionHash": "0x09d536bcfa8b718ec9921e2acad75960751864cd3c6ad0006b5b8c97bf791055",
  "transactionIndex": "0x3b",
  "logIndex": "0x79",
  "removed": false
}
```

**Таблица.** Файл `data/decoded.csv`: UTF-8, разделитель — запятая, одна строка на лог, сортировка по `block` и `log_index`.

| Колонка | Содержимое |
|---|---|
| `block` | номер блока |
| `timestamp_utc` | время блока, например `2026-11-27T00:41:48Z`; пусто, если RPC не прислал поле `blockTimestamp` |
| `tx_hash` | хеш транзакции |
| `log_index` | номер лога внутри блока |
| `event` | `Transfer`, `Approval`, `Deposit` или `Withdrawal` |
| `from` | адрес с контрольной суммой EIP-55 или пусто |
| `to` | то же |
| `amount_raw` | сумма в wei: точное целое, записанное десятичными цифрами |
| `amount` | та же сумма в WETH: точная десятичная запись без экспоненты |

**Правило `from` и `to`.**

| Событие | `from` | `to` |
|---|---|---|
| `Transfer(src, dst, wad)` | `src`, отправитель | `dst`, получатель |
| `Approval(src, guy, wad)` | `src`, владелец токенов | `guy`, кому разрешено их тратить |
| `Deposit(dst, wad)` | пусто | `dst`, кому начислены WETH |
| `Withdrawal(src, wad)` | `src`, у кого списаны WETH | пусто |

У `Deposit` и `Withdrawal` второй стороны в событии нет, поэтому в таблице стоит пустое значение, а не нулевой адрес.

Первые строки таблицы:

```csv
block,timestamp_utc,tx_hash,log_index,event,from,to,amount_raw,amount
12220015,2026-11-27T00:41:48Z,0x09d536bcfa8b718ec9921e2acad75960751864cd3c6ad0006b5b8c97bf791055,121,Transfer,0xC9970147ebF1C6e2cB3369BBf413F740ce474457,0x24a8bD32ee1bCfc6302407Bf46c5DF15DbD9a412,4000000000000000,0.004
12220023,2026-11-27T00:43:24Z,0xdd9751a3881b56572719f71c4365e71d3ee87fd07bccbc6aaa9a94794642e0a8,107,Transfer,0xC9970147ebF1C6e2cB3369BBf413F740ce474457,0x24a8bD32ee1bCfc6302407Bf46c5DF15DbD9a412,5000000000000000,0.005
```

**Excel.** В русской локали Excel ждёт разделитель `;` и округляет длинные числа. Поэтому файл лучше не открывать двойным щелчком, а импортировать: «Данные» → «Из текстового/CSV-файла», разделитель — запятая, для колонок `amount_raw` и `amount` выбрать тип «Текст».

## 6. Как устроено декодирование

Лог в EVM — это адрес контракта, до четырёх тем (`topics`) по 32 байта и поле `data` произвольной длины. Сами по себе это байты без подписей. Смысл им придаёт ABI события.

1. **`topics[0]` — хеш сигнатуры события.** Берётся keccak256 от канонической записи: имя события и типы параметров через запятую, без имён, без слова `indexed` и без пробелов. В исходнике WETH9 написано `uint`, в сигнатуре должно стоять полное имя типа `uint256`. По `topics[0]` декодер и узнаёт, какое событие перед ним.

   | Событие | Каноническая сигнатура | `topics[0]` |
   |---|---|---|
   | Transfer | `Transfer(address,address,uint256)` | `0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef` |
   | Approval | `Approval(address,address,uint256)` | `0x8c5be1e5ebec7d5bd14f71427d1e84f3dd0314c0f7b2291e5b200ac8c7c3b925` |
   | Deposit | `Deposit(address,uint256)` | `0xe1fffcc4923d04b559f4d29a8bfc6cda04eb5b0d3c460751c2402c5c5cc9109c` |
   | Withdrawal | `Withdrawal(address,uint256)` | `0x7fcf532c15f0a6db0bd6d0e038bea71d30d808c7d98cb3bf7268a95bf5081b65` |

2. **Параметры `indexed` лежат в `topics[1:]`**, по одному 32-байтному слову на параметр, в порядке объявления. Адрес занимает последние 20 байт слова, старшие 12 байт обязаны быть нулевыми.
3. **Остальные параметры закодированы в `data`** по правилам ABI. У всех событий WETH9 это одно слово: число uint256.
4. **Адреса приводятся к виду EIP-55**: регистр букв служит контрольной суммой, так адреса показывают обозреватели блоков.
5. **Числа не теряют точность.** uint256 не помещается ни во `float`, ни в 64-битное целое. В Python суммы хранятся как `int` неограниченной длины, в CSV пишутся десятичными цифрами, а значение в токенах получается целочисленным делением на 10^18.
6. **Декодер строгий.** Лог с неизвестным `topics[0]`, лишней или недостающей темой, `data` не той длины, ненулевыми старшими байтами адреса, чужим адресом контракта, блоком вне диапазона или повтором останавливает работу с ошибкой. Молча ничего не пропускается.

В стандартной библиотеке Python нет Keccak-256: `hashlib.sha3_256` — более поздний стандарт с другим байтом дополнения, и его хеши не совпадают с теми, что использует Ethereum. Поэтому в проекте своя реализация, [`scripts/keccak.py`](scripts/keccak.py) примерно на 70 строк. Она сверена с `cast keccak` и с известными значениями, а её перестановка — с `hashlib` на случайных данных.

### Один лог: было → стало

Было — объект из раздела 5. Стало — строка таблицы:

| Колонка | Значение | Откуда |
|---|---|---|
| `block` | `12220015` | `blockNumber` = `0xba766f` |
| `timestamp_utc` | `2026-11-27T00:41:48Z` | `blockTimestamp` = `0x6b08d1cc` |
| `tx_hash` | `0x09d536bc…bf791055` | `transactionHash` |
| `log_index` | `121` | `logIndex` = `0x79` |
| `event` | `Transfer` | `topics[0]` = keccak256 от `Transfer(address,address,uint256)` |
| `from` | `0xC9970147ebF1C6e2cB3369BBf413F740ce474457` | `topics[1]`, последние 20 байт |
| `to` | `0x24a8bD32ee1bCfc6302407Bf46c5DF15DbD9a412` | `topics[2]`, последние 20 байт |
| `amount_raw` | `4000000000000000` | `data` = `0x…0e35fa931a0000` |
| `amount` | `0.004` | `amount_raw`, делённое на 10^18 |

Такой же разбор для любого из 3 588 логов показывает [дашборд](https://ivanroj.github.io/project-4-raw-logs-pipeline/): на первом экране и в разделе «Все логи».

### Та же проверка вручную через cast

```bash
# topics[0]: хеш сигнатуры события
cast sig-event "Transfer(address indexed src, address indexed dst, uint256 wad)"
# 0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef

# data: сумма
cast decode-event --sig "Transfer(address indexed src, address indexed dst, uint256 wad)" \
  0x000000000000000000000000000000000000000000000000000e35fa931a0000
# 4000000000000000 [4e15]

# topics[1] и topics[2]: адреса
cast abi-decode "f()(address)" 0x000000000000000000000000c9970147ebf1c6e2cb3369bbf413f740ce474457
# 0xC9970147ebF1C6e2cB3369BBf413F740ce474457
cast abi-decode "f()(address)" 0x00000000000000000000000024a8bd32ee1bcfc6302407bf46c5df15dbd9a412
# 0x24a8bD32ee1bCfc6302407Bf46c5DF15DbD9a412
```

Если передать `cast logs` объявление события и не указывать `--json`, cast сам декодирует найденные логи. Команда для работающего форка (вывод сокращён):

```bash
cast logs --rpc-url fork --address 0xfFf9976782d46CC05630D1f6eBAb18b2324d6B14 \
  --from-block 12220015 --to-block 12220015 \
  "Transfer(address indexed src, address indexed dst, uint256 wad)"
#   blockNumber: 12220015
#   logIndex: 121
#   decoded:
#     src: 0xC9970147ebF1C6e2cB3369BBf413F740ce474457
#     dst: 0x24a8bD32ee1bCfc6302407Bf46c5DF15DbD9a412
#     wad: 4000000000000000 [4e15]
```

## 7. Результаты

Всё в этом разделе посчитано по `data/decoded.csv` и записано в `data/summary.json`. Те же цифры с подсказками и обозревателем логов есть в [дашборде](https://ivanroj.github.io/project-4-raw-logs-pipeline/).

### События по типам

<img src="docs/img/events.svg" width="560" alt="Доли типов событий: Transfer 62,8 %, Deposit 27,3 %, Approval 5,6 %, Withdrawal 4,3 %">

| Событие | Логов | Доля | Сумма, WETH | Медиана, WETH | Максимум, WETH |
|---|---|---|---|---|---|
| Transfer | 2 254 | 62,8 % | 91.694321953907675754 | 0.002216887162106205 | 19.432190268162950991 |
| Deposit | 979 | 27,3 % | 45.880574767499220322 | 0.00009849 | 23.422260990483080593 |
| Approval | 202 | 5,6 % | — | 0.001109719060280968 | — |
| Withdrawal | 153 | 4,3 % | 12.341246939807266057 | 0.001438433780275094 | 1.931949367155717718 |

3 588 логов пришлись на 2 551 транзакцию: 1 783 транзакции оставили по одному логу, 632 — по два, а больше всего в одной транзакции — 11 логов. Логи контракта есть в 2 028 блоках из 5 000. Логов с неизвестным `topics[0]` нет. Медиана при чётном числе логов — меньшее из двух средних значений.

У Approval сумма и максимум смысла не имеют: 28 разрешений из 202 выданы на 2^256 − 1, то есть без ограничения суммы, а ещё 26 — на ноль. Сумма всех Approval в wei хранится в сводке только как проверка точности: это 79-значное число `3242178498644853471859987580243261419891559570637935793104843511827328652772174`, и оно обязано сойтись до последней цифры.

### Топ-5 адресов по числу логов

<img src="docs/img/top_addresses.svg" width="860" alt="Десять самых активных адресов: число логов по типам событий">

Адрес участвует в логе, если стоит в `from` или в `to`. Если один адрес занимает оба места, лог считается один раз. При равном числе логов выше стоит адрес, который меньше в нижнем регистре. На графике десять адресов, в таблице первые пять.

| № | Адрес | Логов | Доля | Тип | В каких событиях участвует |
|---|---|---|---|---|---|
| 1 | `0x3bFA4769FB09eefC5a80d6E87c3B9C650f7Ae48E` | 888 | 24,7 % | контракт | Deposit: получатель 393 раза. Transfer: отправитель 394, получатель 23. Withdrawal: 22. Approval: 56, в роли того, кому разрешено тратить |
| 2 | `0x24a8bD32ee1bCfc6302407Bf46c5DF15DbD9a412` | 496 | 13,8 % | контракт | только Transfer: отправитель 254, получатель 242 |
| 3 | `0xC9970147ebF1C6e2cB3369BBf413F740ce474457` | 496 | 13,8 % | обычный адрес | только Transfer: отправитель 242, получатель 254 |
| 4 | `0x2020a21b3cfCBf076516b5499A34734c71f71598` | 371 | 10,3 % | обычный адрес с делегированием EIP-7702 | только Transfer: отправитель 193, получатель 178 |
| 5 | `0x0A9d310d6f39b9f17fd8337f898C7fF77efa6a62` | 335 | 9,3 % | контракт | только Transfer: отправитель 160, получатель 175 |

Тип адреса определяет `verify.py` командой `cast code`. Пустой код `0x` — обычный адрес, которым управляет ключ (в выводе `EOA`). Код из 23 байт, начинающийся с `0xef0100`, — тоже обычный адрес, но его владелец по EIP-7702 делегировал исполнение контракту (`EOA+7702`). Любой другой код — контракт (`contract`).

### Кто кому переводит

<img src="docs/img/flows.svg" width="860" alt="Логи Transfer между десятью самыми активными адресами">

Логи Transfer между десятью самыми активными адресами. Номер — место адреса в рейтинге, форма — его тип: квадрат — контракт, круг — обычный адрес, ромб — обычный адрес с делегированием EIP-7702. Дуга сверху означает перевод слева направо, дуга снизу — справа налево, толщина растёт с числом переводов. Две толстые петли — пары адресов № 2 и № 3, № 4 и № 5.

### Активность по часам

<img src="docs/img/hours.svg" width="860" alt="Число логов по часам 27.11.2026, UTC, с разбивкой по типам событий">

Число логов за каждый час 27.11.2026 по UTC. Часы 00 и 18 неполные: первый лог записан в 00:41, последний — в 18:29. За 17 полных часов число логов держится между 140 (час с 04:00) и 261 (час с 10:00), без заметных провалов.

### Наблюдения

1. **Половину активности создают пять адресов.** Топ-5 участвуют в 1 814 логах из 3 588, это 50,6 %. При этом 170 адресов из 435 встречаются ровно в одном логе.
2. **Самый активный адрес ничего не хранит.** Контракт `0x3bFA…e48E` 393 раза получил WETH через Deposit и 394 раза отправил их дальше через Transfer, а его баланс WETH и в начале, и в конце диапазона равен нулю (раздел 8). По таблице видно, что за каждым таким Deposit в той же транзакции идёт Transfer на ту же сумму: контракт оборачивает ETH и сразу передаёт WETH дальше. Так ведут себя контракты-маршрутизаторы обменов, но какой это протокол, по одним логам сказать нельзя.
3. **Две пары адресов перекидывают WETH друг другу.** У адресов № 2 и № 3 поровну логов, и все они — Transfer: 254 перевода от № 2 к № 3 и 183 обратно. Вторая пара — № 4 и № 5: 175 переводов в одну сторону и 160 в другую. Это похоже на работу автоматики, а не на действия людей.
4. **Объём делают единичные крупные операции.** Один депозит на 23.422260990483080593 ETH — больше половины суммы всех 979 депозитов, а медианный депозит равен 0.00009849 ETH.
5. **Разрешения без ограничения суммы встречаются и в тестовой сети.** Из 202 событий Approval 28 выданы на максимум 2^256 − 1, а 26 — на ноль.

Sepolia — тестовая сеть: ETH и WETH здесь ничего не стоят, а активность создают тесты разработчиков, краны и боты. Эти цифры описывают работу контракта и автоматики вокруг него, а не поведение реальных пользователей.

### Дашборд

[`docs/index.html`](docs/index.html) — одна страница без внешних скриптов и шрифтов. Данные встроены в неё, поэтому она открывается и с диска, и [с GitHub Pages](https://ivanroj.github.io/project-4-raw-logs-pipeline/). Её собирает `scripts/report.py` последним шагом пайплайна. У страницы строгая политика Content-Security-Policy: браузер выполняет только те скрипты и стили, с которыми она собрана, и ничего не загружает из сети.

<img src="docs/img/dashboard.png" width="880" alt="Дашборд: лог по байтам, ключевые цифры, шаги пайплайна и события по типам">

Что в ней есть:

- первым экраном — лог по байтам: каждое слово записано группами по 4 байта, а под ним то, что из него получил декодер;
- цифры и графики из этого раздела со всплывающими подсказками; тёмная тема оформлена как синька чертежа, светлая как калька, по умолчанию выбирается системная;
- результаты трёх проверок с числами из `verify.json`;
- обозреватель всех 3 588 логов: фильтр по типу события, поиск по адресу, транзакции и блоку, сортировка, управление с клавиатуры; адрес страницы запоминает фильтр и выбранный лог, поэтому ссылкой можно указать на конкретный лог;
- разбор выбранного лога: какое поле таблицы из каких байтов сырого лога получено, и готовая команда `cast` для ручной проверки;
- декодер на JavaScript с теми же строгими правилами, что в `decode.py`: в него можно вставить свой лог или сломать пример и увидеть отказ.

<img src="docs/img/explorer.png" width="880" alt="Обозреватель логов и разбор выбранного лога по байтам">

Страница проверяет сама себя: при открытии она заново считает keccak256 от сигнатур событий на JavaScript и сравнивает с `topics[0]`, которые посчитал Python.

### Та же таблица в SQLite

`python scripts/decode.py --sqlite` дополнительно собирает `data/logs.sqlite` с одной таблицей `logs`. Колонки те же, что в CSV, только `from` и `to` названы `from_address` и `to_address`, потому что `FROM` и `TO` — ключевые слова SQL, а пустые значения записаны как `NULL`. Суммы хранятся текстом: uint256 не помещается в 64-битный `INTEGER` SQLite. Файл не хранится в репозитории.

`python scripts/sql_examples.py` выполняет четыре запроса и сверяет каждый со сводкой: логи по типам событий, топ-5 адресов, точные суммы по типам и логи по часам. Например, логи по часам:

```sql
SELECT substr(timestamp_utc, 1, 13) AS hour, COUNT(*) AS logs
FROM logs
WHERE timestamp_utc IS NOT NULL
GROUP BY hour
ORDER BY hour;
```

Для точных сумм скрипт регистрирует в SQLite свою агрегатную функцию `sum_exact`, которая складывает числа как целые Python. Встроенный `SUM` вернул бы число с плавающей точкой и потерял младшие разряды.

## 8. Проверка корректности

Декодер может ошибиться тихо: потерять часть логов, перепутать отправителя с получателем, округлить большое число. Поэтому результат проверяется независимо от декодера. `scripts/verify.py` через тот же форк читает состояние сети на блоке перед диапазоном и на последнем блоке диапазона и сравнивает изменение с тем, что получается из таблицы.

**1. Инвариант ETH.** WETH9 выпускает токены только в обмен на ETH: событие Deposit означает, что ETH пришёл на контракт, Withdrawal — что ушёл. Значит, изменение баланса ETH на контракте за диапазон обязано равняться сумме Deposit минус сумма Withdrawal. Один потерянный или неверно декодированный лог этих типов — и равенство нарушится.

**2. Инвариант `balanceOf`.** Изменение баланса WETH любого адреса равно входящим Transfer минус исходящие Transfer плюс Deposit минус Withdrawal этого адреса. У WETH9 выпуск и сжигание токенов — это Deposit и Withdrawal, а не Transfer с нулевого адреса, поэтому баланс сходится только по трём типам событий вместе. Проверяются десять самых активных адресов.

**3. Сверка с cast.** Для шести логов каждого типа (четыре с равным шагом начиная с первого, последний и лог с самой большой суммой) `cast sig-event` заново считает `topics[0]`, а `cast abi-decode` декодирует слова из `topics` и `data`. Результат должен совпасть со строками таблицы. Заодно проверяется, что в `raw_logs.json` и `decoded.csv` одни и те же логи.

Вывод `python scripts/verify.py` на основном наборе данных, все суммы в wei:

```text
[verify] 1/3 ETH held by the contract, wei
         balance at block 12219999: 192553343483130442424245
         balance at block 12224999: 192586882810958134378510
         change:               33539327827691954265
         Deposit - Withdrawal: 33539327827691954265  OK
[verify] 2/3 balanceOf of the 10 most active addresses, blocks 12219999 -> 12224999, wei
         0x3bFA4769FB09eefC5a80d6E87c3B9C650f7Ae48E contract  888 logs: 0 -> 0
             change +0, from logs +0  OK
         0x24a8bD32ee1bCfc6302407Bf46c5DF15DbD9a412 contract  496 logs: 204200000000000000 -> 218000000000000000
             change +13800000000000000, from logs +13800000000000000  OK
         0xC9970147ebF1C6e2cB3369BBf413F740ce474457 EOA       496 logs: 15000000000000000 -> 1200000000000000
             change -13800000000000000, from logs -13800000000000000  OK
         0x2020a21b3cfCBf076516b5499A34734c71f71598 EOA+7702  371 logs: 174764756894149630 -> 145050953560336225
             change -29713803333813405, from logs -29713803333813405  OK
         0x0A9d310d6f39b9f17fd8337f898C7fF77efa6a62 contract  335 logs: 21571159675264014 -> 34505672901847161
             change +12934513226583147, from logs +12934513226583147  OK
         0xeE567Fe1712Faf6149d80dA1E6934E354124CfE3 contract  234 logs: 0 -> 0
             change +0, from logs +0  OK
         0x3289680dD4d6C10bb19b899729cda5eEF58AEfF1 contract  174 logs: 102435470762382450649 -> 104623651765291209798
             change +2188181002908759149, from logs +2188181002908759149  OK
         0x4D2EfE2b53379761EDAa59Fe2ccd8f2E46943Af9 EOA       138 logs: 409380998038856450 -> 421181744048461039
             change +11800746009604589, from logs +11800746009604589  OK
         0x6Ce0896eAE6D4BD668fDe41BB784548fb8F59b50 contract  126 logs: 55551367744168952708 -> 56700916567206262415
             change +1149548823037309707, from logs +1149548823037309707  OK
         0x66E741b5E4D10fF2835163c1cdF1A9Ff1F226885 EOA       118 logs: 14800000000000000 -> 14800000000000000
             change +0, from logs +0  OK
[verify] 3/3 cast decodes a sample of raw logs to the same values as decoded.csv
         raw_logs.json: 3588 logs, decoded.csv: 3588 rows, same keys  OK
         Approval: topic0 OK, 6 of 6 sampled logs match  OK
         Transfer: topic0 OK, 6 of 6 sampled logs match  OK
         Deposit: topic0 OK, 6 of 6 sampled logs match  OK
         Withdrawal: topic0 OK, 6 of 6 sampled logs match  OK
[verify] all checks passed, saved data/verify.json
```

Те же результаты `verify.py` сохраняет в [`data/verify.json`](data/verify.json) вместе с контрольной суммой SHA-256 таблицы, которую он проверял. Дашборд показывает проверки, только если эта сумма совпадает с текущим `decoded.csv`, так что устаревший результат не выдаётся за свежий.

Как читать эти числа. На контракте стало больше на 33539327827691954265 wei, то есть на 33.539327827691954265 ETH, и ровно столько даёт разность сумм Deposit и Withdrawal из таблицы. Адрес `0xC997…4457` потерял 13800000000000000 wei WETH, а адрес `0x24a8…a412` получил столько же: это пара из наблюдения 3. У контракта `0x3bFA…e48E` баланс не изменился и равен нулю.

**4. Второй контракт.** Тот же код без единой правки, только с другими переменными окружения, запущен на другой реализации WETH, `0x7b79995e5f793A07Bc00c21412e50Ecae098E7f9`, на тех же блоках. Получилось 10 502 лога: Transfer 5 310, Approval 2 774, Deposit 2 161, Withdrawal 257. Все три проверки прошли, ETH на контракте изменился на 1751380825893712764 wei — столько же, сколько Deposit минус Withdrawal. Команда есть в разделе 4, её результаты в репозиторий не входят.

**5. Тесты без сети.** `python -m unittest discover -s tests` запускает 80 тестов. Часть проверяет кирпичики: известные значения Keccak-256, `topics[0]` четырёх событий, адреса EIP-55, первый лог каждого типа, ошибки формы лога, неизвестный `topics[0]`, число 2^256 − 1. Другая часть работает с данными репозитория:

- `decoded.csv`, `summary.json` и дашборд побайтно совпадают с тем, что код выдаёт сейчас;
- каждая строка таблицы кодируется обратно в `topics` и `data` своего сырого лога, то есть декодирование ничего не теряет;
- `verify.json` относится именно к этой таблице;
- цифры в этом README есть в `summary.json` и `verify.json`: если данные изменятся, тест укажет на устаревший текст;
- декодер дашборда на JavaScript даёт на всех 3 588 логах те же строки, что Python, и отвергает те же испорченные логи. Этому тесту нужен Node.js, без него он пропускается.

**6. Повторяемость.** Два запуска подряд дают побайтно одинаковые файлы в `data/` и `docs/`. Результат не меняется и тогда, когда Anvil работает от запасного RPC.

**7. CI.** При каждой отправке кода GitHub Actions запускает тесты на Ubuntu, Windows и macOS с Python от 3.8 до 3.15, а также полный пайплайн на всех трёх системах. Прогон пайплайна заканчивается командой `git status`: рабочая папка обязана остаться чистой. Так каждый прогон заново доказывает, что файлы в репозитории получаются из сети байт в байт, в том числе со старым bash 3.2 из macOS. Действия GitHub в обоих workflow закреплены по коммитам, а не по тегам; раз в месяц Dependabot предлагает их обновления.

Проверки ловят настоящие ошибки, это проверено при разработке. Если убрать из сырых данных один лог Deposit, расходится инвариант ETH. Если убрать один Transfer, расходится `balanceOf` у обоих участников перевода. Если изменить в таблице одну сумму на 1 wei, расходятся и `balanceOf`, и сверка с cast.

Границы этих проверок:

- События Approval балансы не меняют, поэтому инварианты их не касаются. Approval проверяются сверкой с cast на выборке и тестами.
- Инвариант ETH опирается на устройство WETH9. ETH можно отправить на контракт и в обход функции `deposit`, например через `selfdestruct`, и тогда события не будет. В выбранном диапазоне такого не было: равенство выполняется точно.
- Проверки 1 и 2 написаны для WETH. Для другого контракта их придётся заменить его собственными правилами учёта.

## 9. Ограничения и подводные камни

Про сеть и RPC. Состояние на 28.11.2026; публичные RPC меняют лимиты и иногда исчезают.

- **RPC из общей инструкции курса не работает.** `https://sepolia.drpc.org` на бесплатном тарифе отвечает ошибкой `chain is not available on free plan`. Поэтому основной RPC здесь — Tenderly, запасной — ethPandaOps. Если переменная `SEPOLIA_RPC_URL` уже экспортирована по инструкции курса, пайплайн сначала попробует её, получит отказ и перейдёт на запасной RPC.
- **Не каждый RPC хранит историю.** `https://ethereum-sepolia-rpc.publicnode.com` отдаёт состояние только примерно за последние 10 000 блоков, на более старые отвечает `pruned history unavailable`. Anvil пересылает запросы старого состояния и логов исходному RPC, так что ограничения провайдера действуют и через форк. `run_pipeline.sh` проверяет это при старте: читает баланс контракта на блоке перед диапазоном.
- **Лимиты `eth_getLogs`.** Tenderly возвращает не больше 20 000 логов за запрос, ethPandaOps принимает диапазон не шире 30 000 блоков. Поэтому `cast logs` вызывается с `--query-size 1000` и делит диапазон на части.
- **Границы диапазона обязательны.** По документации Foundry без `--from-block` и `--to-block` команда `cast logs` запрашивает всю историю сети. А запрос блоков выше блока форка кончается ошибкой `BlockOutOfRangeError`, поэтому скрипты заранее проверяют, что `TO_BLOCK` не больше `FORK_BLOCK`.
- **Ошибка `cast` приходит в stdout.** При сбое `cast logs --json` печатает описание ошибки в формате JSON в стандартный вывод. Простое перенаправление в `raw_logs.json` затёрло бы хорошие данные, поэтому `fetch_logs.sh` пишет во временный файл и заменяет им результат только после проверок.
- **Это тестовая сеть.** Активность в Sepolia создают разработчики и боты, выводы о поведении пользователей по этим данным делать нельзя.

Про сам декодер.

- **Только простые типы.** Поддержаны параметры `address` и `uintN`. Строки, `bytes`, массивы и анонимные события не поддержаны: декодер откажется от такого ABI с понятной ошибкой. Для WETH9 этого достаточно.
- **Событие не из ABI останавливает работу.** Если у контракта есть события, которых нет в файле ABI, их нужно туда добавить.
- **Время блока — необязательное поле.** Оба RPC присылают `blockTimestamp` в каждом логе. Если RPC его не пришлёт, колонка `timestamp_utc` и статистика по часам останутся пустыми.
- **Нефинализированные блоки.** Диапазон выбран среди финализированных блоков. В свежих блоках возможна реорганизация цепочки, и набор логов может измениться.

Про Windows.

- **Консоль в кодировке cp1251.** Скрипты печатают только ASCII, а файлы читают и пишут в UTF-8.
- **Переводы строк.** Git на Windows по умолчанию превращает LF в CRLF: bash-скрипты перестают запускаться, а файлы данных меняют содержимое. Файл `.gitattributes` закрепляет LF для исходников и запрещает преобразование в папке `data/`.
- **Лог Anvil** пишется в `.tmp/anvil.log` и в репозиторий не входит: в нём напечатаны общеизвестные тестовые приватные ключи, на которые срабатывают сканеры секретов.

Про дашборд и видео.

- **Дашборд статический.** Он показывает результат последнего запуска и сам к сети не обращается. Все строки таблицы встроены в страницу, поэтому для миллионов логов такой подход не годится.
- **Видео и скриншоты не пересобираются пайплайном.** Их записывает [`tools/record_demo.py`](tools/record_demo.py), которому, в отличие от пайплайна, нужны Pillow, ffmpeg и Chrome. После заметных изменений в выводе скриптов запись стоит повторить.

## 10. Что можно сделать дальше

- Поддержать динамические типы ABI (строки, `bytes`, массивы, структуры), чтобы декодировать события любого контракта.
- Докачивать данные: помнить последний обработанный блок и выгружать только новые логи.
- Подписать адреса: по верифицированным исходникам на Etherscan или Sourcify узнать, какие контракты стоят за самыми активными адресами.
- Собирать в одну таблицу несколько контрактов и работать с прокси, у которых ABI событий принадлежит контракту-реализации.
- Запрашивать время блока отдельно, если RPC не присылает `blockTimestamp`.
- Перейти на DuckDB или Parquet и постраничную загрузку в дашборде, когда логов станут миллионы.

## Лицензия

[MIT](LICENSE)
