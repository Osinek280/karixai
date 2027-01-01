# Instrukcja

Potrzebny jest Docker z Compose. W folderze projektu uruchom:

```sh
docker compose up -d --build --wait
```

Panel otworzysz pod adresem http://localhost:8100. Działa tylko na tym komputerze, bo nie ma logowania. Inny port ustawisz w pliku `.env`, np. `WEB_PORT=8200`.

## Pierwsze kroki

Strona Start pokazuje, co jest już zrobione. W Ustawieniach:

1. **Klucz OpenAI.** Ocenia twórców i pisze szkice. Obok możesz ustawić miesięczny limit w dolarach.
2. **Klucz YouTube.** W [Google Cloud](https://console.cloud.google.com/apis/library/youtube.googleapis.com) włącz „YouTube Data API v3”, a potem w „Credentials” utwórz „API key”. Klucz jest bezpłatny i daje 100 wyszukiwań dziennie.
3. **Poczta.** Dla Gmaila potrzebne jest [hasło aplikacji](https://myaccount.google.com/apppasswords), a nie zwykłe hasło. Dla własnej domeny wpisz serwery podane przez dostawcę poczty. Sprawdzenie loguje się do skrzynki i niczego nie wysyła.
4. **Stopka i powiadomienia.** Stopka dodaje się do każdego maila. Na adres powiadomień przychodzi mail o zgodzie i o rozmowie, która czeka na decyzję.

Potem dodaj produkt: opis, wymagania wobec twórców i oferty w kolejności, w jakiej mają być proponowane. Wymaganie obowiązkowe decyduje, czy twórca dostanie maila. Dodatkowe wpływa tylko na kolejność.

## Szukanie twórców

Na stronie Wyszukiwania wybierz produkt i wpisz frazy albo kliknij „Zaproponuj z AI”. Aplikacja ocenia znalezione kanały i przy każdym pokazuje powody oraz adresy:

- Twórca, który spełnia wymagania i ma pewny adres, trafia do kolejki wiadomości.
- Przy wątpliwościach trafia do „Do sprawdzenia” i czeka na Ciebie. Na niepewny adres nic nie wychodzi.

## Tryby wysyłki

Po instalacji działa tryb testowy. Zmienisz go w Ustawieniach:

- **Testowy:** maile trafiają tylko do lokalnej skrzynki http://localhost:8125 i nie opuszczają komputera.
- **Próbny:** prawdziwa poczta, ale tylko na adresy z listy dozwolonych.
- **Prawdziwy:** maile do twórców. Przed włączeniem zobaczysz liczbę odbiorców. Potem pierwsze oferty wychodzą bez pytania, domyślnie do 30 wiadomości na dobę.

„Zatrzymaj wysyłkę” na stronie Rozmowy działa od razu. Wysyłka rusza dopiero po kliknięciu „Wznów wysyłkę”.

## Próba między dwiema własnymi skrzynkami

Zrób ją przed włączeniem prawdziwej wysyłki. Potrzebne są dwie skrzynki: jedna podłączona do aplikacji, druga odgrywa twórcę.

1. W Ustawieniach podłącz pierwszą skrzynkę.
2. Wpisz adres drugiej w „Dozwolone adresy w trybie próbnym” i zapisz.
3. Wybierz tryb próbny.
4. Na stronie Rozmowy kliknij „Zacznij próbną rozmowę” i podaj adres drugiej skrzynki.
5. Z drugiej skrzynki odpisz odmownie. W ciągu kilku minut w rozmowie pojawi się szkic z kolejną ofertą, o ile produkt ma więcej niż jedną.
6. Zatwierdź szkic, a potem z drugiej skrzynki odpisz, że się zgadzasz.
7. Rozmowa powinna mieć stan „Zgoda”, a na adres powiadomień powinien przyjść mail.

Sprawdź też, czy pierwsza oferta nie trafiła do spamu.

## Odpowiedzi twórców

Aplikacja czyta skrzynkę co 2 minuty i niczego w niej nie zmienia.

- **Odmowa:** powstaje szkic z kolejną ofertą. Wychodzi dopiero po Twoim zatwierdzeniu.
- **Pytanie:** powstaje szkic odpowiedzi, który poprawiasz i zatwierdzasz.
- **Własna cena:** rozmowa czeka na Twoją decyzję.
- **Zgoda:** dostajesz powiadomienie i dalej rozmawiasz ze swojej poczty.
- **Prośba, by nie pisać:** adres zostaje zablokowany dla wszystkich produktów.
- **Cisza:** po 7 dniach wychodzi jedno ponowienie, o ile skrzynkę dało się przed chwilą sprawdzić.

Rozmowy czekające na decyzję są na stronie Start. Jeśli odpiszesz twórcy ze swojej poczty, aplikacja uzna, że prowadzisz rozmowę samodzielnie, i przestanie w niej pisać.

W trybie testowym możesz w rozmowie odegrać twórcę i przesunąć czas o 7 dni.

## Gdy coś nie działa

- **Klucz lub skrzynka ma znacznik „Problem”:** opis jest pod spodem w Ustawieniach. Po poprawieniu kliknij „Sprawdź”.
- **Wiadomości czekają w kolejce:** powód jest na górze strony Rozmowy. Maile rozkładają się na całą dobę, więc przerwy między nimi są normalne.
- **Wyszukiwanie stoi:** mógł skończyć się dzienny limit YouTube albo Twój miesięczny limit OpenAI. Powód widać przy wyszukiwaniu.
- **„Zadanie w tle nie powiodło się” na stronie Start:** kliknij „Ponów”. Gdy to nie pomoże, sprawdź `docker compose logs worker`.

## Obsługa

- `docker compose ps` pokazuje stan usług.
- `docker compose logs -f worker` pokazuje pracę w tle.
- Nowa wersja: zrób kopię bazy, a potem `git pull` i `docker compose up -d --build --wait`.
- `docker compose down` zatrzymuje aplikację i zachowuje dane. **Opcja `-v` usuwa je na stałe.**

## Wersja pokazowa

Cała aplikacja na wymyślonych danych, bez kluczy i bez prawdziwej skrzynki. Ma osobną bazę, więc nie miesza się z właściwą:

```sh
docker compose -f compose.yaml -f compose.demo.yaml up -d --build --wait
```

Panel otworzysz pod adresem http://localhost:8101, a skrzynkę testową pod http://localhost:8126. Produkt, stopka i udawane klucze są już wpisane. Wersję pokazową razem z jej danymi usuniesz tak:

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

Testy tworzą w PostgreSQL osobną, tymczasową bazę. Testy poczty same uruchamiają w Dockerze serwer GreenMail:

```sh
docker run -d --name karixai-testdb -e POSTGRES_USER=karix -e POSTGRES_PASSWORD=karix-test -p 5432:5432 postgres:17-alpine
cd backend
pip install -r requirements-dev.txt
pytest
```
