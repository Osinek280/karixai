# Instrukcja

Potrzebny jest Docker z Compose. W folderze projektu uruchom:

```sh
docker compose up -d --build --wait
```

Panel otworzysz pod adresem http://localhost:8100. Działa tylko na tym komputerze, bo nie ma logowania. Inny port ustawisz w pliku `.env`, np. `WEB_PORT=8200`.

- `docker compose ps` pokazuje stan usług.
- `docker compose logs -f worker` pokazuje pracę w tle.
- `docker compose down` zatrzymuje aplikację i zachowuje dane. **Opcja `-v` usuwa je na stałe.**

## Wersja pokazowa

Cała aplikacja na wymyślonych danych, bez kluczy i bez prawdziwej skrzynki. Ma osobną bazę, więc nie miesza się z właściwą:

```sh
docker compose -f compose.yaml -f compose.demo.yaml up -d --build --wait
```

Panel otworzysz pod adresem http://localhost:8101. W Ustawieniach wpisz jako klucz dowolny ciąg co najmniej 20 znaków. Wersję pokazową razem z jej danymi usuniesz tak:

```sh
docker compose -f compose.yaml -f compose.demo.yaml down -v
```

## Kopia i przywracanie bazy

Kopia trafia do folderu `backups`. Można ją robić w trakcie pracy aplikacji:

```sh
docker compose run --rm backup
```

Przywrócenie zastępuje obecne dane wybraną kopią:

```sh
docker compose stop api worker
docker compose run --rm restore nazwa-pliku.dump
docker compose up -d
```

- Po przywróceniu wysyłka jest wstrzymana. Kopia nie zna maili wysłanych po jej utworzeniu, więc przed wznowieniem sprawdź rozmowy.
- Poprzednia baza zostaje pod nazwą `karix_previous` do następnego przywracania.
- Hasło poczty i klucze są w kopii zaszyfrowane, a klucz szyfrujący do niej nie trafia. Na innym komputerze wpisz je ponownie.
- Kopia zawiera dane twórców i treść rozmów, więc przechowuj ją w bezpiecznym miejscu.

## Testy

Testy potrzebują PostgreSQL i tworzą w nim osobną, tymczasową bazę:

```sh
docker run -d --name karixai-testdb -e POSTGRES_USER=karix -e POSTGRES_PASSWORD=karix-test -p 5432:5432 postgres:17-alpine
cd backend
pip install -r requirements-dev.txt
pytest
```
