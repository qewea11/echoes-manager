# Echoes Manager

Современный тёмный кроссплатформенный (Linux + Windows) менеджер сборки **ECHOES OF THE REALM** для Minecraft 1.21.1 NeoForge.

## Возможности

- **Главная / Обновление**
  - Автопоиск **Freesm Launcher** и **Prism Launcher** (включая Flatpak на Linux и `%APPDATA%` на Windows) и выбор инстанса.
  - Проверка обновлений и скачивание сборки из **GitHub Releases**, установка из локального `.zip` или по прямой ссылке.
  - Защита данных игрока: папки `saves/`, `screenshots/`, `xaero/` и `journeymap/` **никогда не перезаписываются и не удаляются**.
  - Помощник загрузки последней версии **Freesm Launcher** или **Prism Launcher**.
- **Моды и Пресеты**
  - 3 готовых пресета (`Максимум FPS`, `Баланс (Рекомендуемый)`, `Максимум Атмосферы`).
  - Переключение 16 опциональных модов (`.jar` ↔ `.jar.disabled`) с поиском и бейджами нагрузки на FPS.
- **Графика и Клавиши**
  - 4 пресета графики (`Слабый ПК / Максимум FPS`, `Баланс`, `Красивый`, `Ультра`).
  - Переключатель шейдеров (`Mellow v3.5.1`, `MakeUp UltraFast`, `Miniature Shader`, выкл) и базового ресурспака (`Whimscape`, `Faithful 64x`, `Ванилла`) с сохранением оверлей-паков.
  - Восстановление удобной раскладки клавиш без конфликтов.
- **Java и Лаунчер**
  - Автоопределение ОЗУ и безопасная рекомендация, выбор и скачивание **Oracle GraalVM** / **Eclipse Temurin** / **OpenJDK** (21/25 LTS) прямо в папку `java/` лаунчера.
  - Оптимизированные наборы флагов JVM (`G1GC + CompactObjectHeaders`, `Aikar G1GC`, `Generational ZGC`).

## Запуск из исходников

```bash
chmod +x build_linux.sh
# Создание окружения (рекомендуется uv)
uv venv .venv
uv pip install --python .venv/bin/python -r requirements.txt
.venv/bin/python main.py
```

## Как публиковать обновления сборки через GitHub Releases

1. Создайте репозиторий на GitHub (например, `MyNick/echoes-of-the-realm`).
2. Упакуйте клиентскую сборку в `.zip` (можно хранить папки `mods/`, `config/`, `resourcepacks/`, `shaderpacks/`, `options.txt`, `mmc-pack.json`, `instance.cfg` в корне архива или внутри `.minecraft/`).
3. Перейдите в **Releases → Draft a new release**, укажите тег версии (например, `v1.2.0`), напишите список изменений и прикрепите `.zip`-файл.
4. В **Echoes Manager** на вкладке «Главная / Обновление» укажите `MyNick/echoes-of-the-realm` и нажмите **«Проверить обновления»**.

## Сборка исполняемого файла (.exe и Linux-бинарник)

- **Linux:** `./build_linux.sh` → `dist/EchoesManager`
- **Windows:** `build_windows.bat` → `dist\EchoesManager.exe`
- **Автосборка в GitHub Actions:** при пуше тега `v*` workflow [`.github/workflows/build.yml`](.github/workflows/build.yml) автоматически собирает оба бинарника и прикрепляет их к релизу.
