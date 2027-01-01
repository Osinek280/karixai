# Instrukcja

Potrzebny jest Docker z Compose. W folderze projektu uruchom:

```sh
docker compose up -d --build --wait
```

Panel otworzysz pod adresem http://localhost:8100. Działa tylko na tym komputerze, bo nie ma logowania. Inny port ustawisz w pliku `.env`, np. `WEB_PORT=8200`.

## Wysyłka

Po instalacji działa tryb testowy: maile trafiają tylko do lokalnej skrzynki http://localhost:8125 i nie opuszczają komputera. Tryb zmienisz w Ustawieniach:

- **Testowy:** nic nie wychodzi na zewnątrz.
- **Próbny:** Twoja prawdziwa skrzynka, ale tylko na adresy, które wpiszesz.
- **Prawdziwy:** maile do twórców. Wymaga stopki i potwierdzenia liczby odbiorców.

Próbną rozmowę z własnym adresem zaczniesz na stronie Rozmowy.

## Odpowiedzi twórców

Aplikacja czyta skrzynkę co 2 minuty i niczego w niej nie zmienia. Ponowienie wychodzi po 7 dniach ciszy i tylko wtedy, gdy skrzynkę dało się przed chwilą sprawdzić. Szkice i odpowiedzi, które wymagają Twojej decyzji, są na stronie Rozmowy. W rozmowie testowej możesz odegrać twórcę i przesunąć czas o 7 dni.

## Obsługa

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
