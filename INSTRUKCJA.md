# Instrukcja

Potrzebny jest Docker z Compose. W folderze projektu uruchom:

```sh
docker compose up -d --build --wait
```

Panel otworzysz pod adresem http://localhost:8100. Działa tylko na tym komputerze, bo nie ma logowania. Inny port ustawisz w pliku `.env`, np. `WEB_PORT=8200`.

- `docker compose ps` pokazuje stan usług.
- `docker compose logs -f worker` pokazuje pracę w tle.
- `docker compose down` zatrzymuje aplikację i zachowuje dane. **Opcja `-v` usuwa je na stałe.**

## Testy

Testy potrzebują PostgreSQL i tworzą w nim osobną, tymczasową bazę:

```sh
docker run -d --name karixai-testdb -e POSTGRES_USER=karix -e POSTGRES_PASSWORD=karix-test -p 5432:5432 postgres:17-alpine
cd backend
pip install -r requirements-dev.txt
pytest
```
