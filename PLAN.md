# Plan budowy nowego karixai

Wersja z 1 stycznia 2027, zaakceptowana do budowy.

Nowe karixai powstanie w siedmiu etapach: od produktu, przez wyszukiwanie twórców, po automatyczną rozmowę mailową. Do czasu świadomego włączenia wysyłki żaden mail nie wyjdzie do twórcy.

## Decyzje

Wszystkie decyzje potrzebne do budowy zapadły 1 stycznia 2027.

| Sprawa | Decyzja |
| --- | --- |
| Źródło danych | Oficjalne YouTube Data API. Klucz wklejasz w Ustawieniach, obok klucza OpenAI |
| Brak odpowiedzi | Jedno ponowienie na ofertę po 7 dniach. Po kolejnych 7 dniach ciszy rozmowa się kończy |
| Pytanie twórcy | AI pisze szkic, Ty zatwierdzasz |
| Własna stawka lub niejasna odpowiedź | Decydujesz Ty, bez szkicu |
| Zgoda twórcy | Powiadomienie w panelu i mailem na adres podany w Ustawieniach |
| Prototyp | Nic z niego nie przenosimy: ani kodu, ani danych, ani ekranów |

Otwarta zostaje widoczność repozytorium, które jest teraz publiczne. Nie blokuje to budowy. Do repozytorium nigdy nie trafią dane twórców ani klucze.

## Co jest już ustalone

Te zasady pochodzą z README i wcześniejszych decyzji, więc nie wymagają ponownej odpowiedzi.

- **Wymagania** należą do produktu, nie do wyszukiwania. Temat może być dowolny.
- **Pierwsza wiadomość** wychodzi bez zatwierdzania, gdy twórca spełnia wszystkie obowiązkowe wymagania.
- **Kolejna oferta** zawsze czeka na Twoje zatwierdzenie, z podglądem całej rozmowy.
- **Brak danych lub niepewny adres** kieruje twórcę do „Do sprawdzenia”. Taki twórca nie dostaje maila automatycznie.
- **Tempo:** maile trafiają do kolejki od razu po znalezieniu twórcy, na start do 30 dziennie, z odstępami, przez całą dobę. Słowo „natychmiast” z README oznacza więc wejście do kolejki.
- **Kilka produktów:** twórca może dostać maile o różnych produktach, ale nie w trakcie otwartej rozmowy.
- **Twórcy z bazy:** po wyszukiwaniu system ocenia także znanych już twórców, którzy pasują do produktu.
- **Treść maila** to treść oferty z polami, np. nazwą kanału, produktu i opisem, oraz stopka. Gdy brakuje danych do użytego pola, mail nie wychodzi, a twórca trafia do „Do sprawdzenia”.
- **Testy** używają lokalnej skrzynki. Prawdziwą wysyłkę włącza użytkownik, z własnym kluczem OpenAI.

## Uzupełnienia README

README nie opisuje tych sytuacji. Przyjmuję poniższe zasady i każdą można później zmienić.

- **Temat maila:** oferta w README ma tylko nazwę i treść, więc produkt dostaje jedno pole na temat maila. Kolejne wiadomości idą jako odpowiedzi w tym samym wątku.
- **Ekran kluczy OpenAI i YouTube:** pole na klucz oraz przyciski zapisu, zmiany i sprawdzenia. Zdjęcia wspomniane w README pomijamy, zgodnie z decyzją Szymona.
- **Pusta stopka:** nie da się włączyć prawdziwej wysyłki, bo każda wiadomość ma ją zawierać.
- **Zmiana oferty w trakcie rozmów:** wysłane wiadomości zostają bez zmian. Ponowienie powtarza ofertę w wysłanej wersji, a następna oferta bierze aktualną treść i kolejność.
- **Zmiana wymagań:** twórcy są oceniani od nowa. Rozpoczęte rozmowy trwają, a wiadomości czekające w kolejce do niepasujących twórców są wycofywane.
- **Usunięcie produktu:** wymaga potwierdzenia i kończy jego rozmowy. Historia i blokady adresów zostają.
- **Brak klucza OpenAI lub środków:** frazy można wpisać ręcznie, ale ocena i ponowienia czekają. Nikt nie dostaje maila bez oceny.

## Jak działa wyszukiwanie

Każda fraza szuka po filmach, po kanałach albo w obu miejscach, zależnie od dwóch checkboxów. Co najmniej jeden musi być zaznaczony.

1. AI proponuje frazy z opisu i wymagań produktu, a Ty je poprawiasz.
2. Wyniki łączą się w jedną listę bez powtórek. Kanał trafiony kilka razy jest sprawdzany wcześniej.
3. System pobiera opis kanału, subskrypcje i 10 ostatnich filmów z opisami, a potem szuka w nich adresów e-mail.
4. Najpierw sprawdzane są twarde wymagania: język, subskrypcje i data ostatniego filmu. To nic nie kosztuje.
5. AI ocenia temat i rodzaj treści tylko u twórców, którzy przeszli krok 4. Przy każdym kryterium zapisuje wynik i cytat, na którym się oparło.
6. Wynik to „Pasuje”, „Nie pasuje” albo „Do sprawdzenia”. Kryteria dodatkowe zmieniają tylko kolejność.

Limit „nowych twórców do sprawdzenia” nie obejmuje powtórek ani twórców niedawno odrzuconych z tego samego powodu.

**Limity API:** [100 wyszukiwań dziennie, osobno 10 000 jednostek na pozostałe odczyty](https://developers.google.com/youtube/v3/determine_quota_cost), do [50 wyników na zapytanie](https://developers.google.com/youtube/v3/docs/search/list). Pięć fraz w obu źródłach zużywa 10 zapytań i daje do 500 wyników przed usunięciem powtórek. Dziennie wystarczy to na około 10 takich wyszukiwań. Po wyczerpaniu limitu wyszukiwanie czeka i rusza samo następnego dnia.

## Jak działa rozmowa

Jedna rozmowa to jeden twórca i jeden produkt. Każda sytuacja ma jeden określony skutek.

| Sytuacja | Co robi system | Kto decyduje |
| --- | --- | --- |
| Twórca pasuje i ma pewny adres | Wysyła pierwszą ofertę ze stopką | System |
| 7 dni bez odpowiedzi | Wysyła tę samą ofertę, lekko przeredagowaną przez AI | System |
| Kolejne 7 dni bez odpowiedzi | Kończy rozmowę jako „Brak odpowiedzi” | System |
| Zatwierdzona odpowiedź lub kolejna oferta | Wysyła ją i liczy 7 dni od nowa. Ponowienie nadal jest jedno na ofertę | System |
| Zgoda | Zatrzymuje automat i powiadamia | Ty przejmujesz rozmowę |
| Odmowa, jest następna oferta | Przygotowuje odpowiedź z następną ofertą | Ty zatwierdzasz |
| Odmowa, oferty się skończyły | Kończy rozmowę jako „Wyczerpane oferty” | System |
| Pytanie | Przygotowuje odpowiedź na podstawie danych produktu | Ty zatwierdzasz |
| Własna stawka lub niejasna treść | Oznacza „Wymaga decyzji” | Ty |
| Prośba, by nie pisać | Kończy rozmowę i blokuje adres we wszystkich produktach | System |
| Automatyczna odpowiedź, np. urlop | Nie uznaje jej za odpowiedź, termin 7 dni biegnie dalej | System |
| Mail nie dotarł | Kończy rozmowę i oznacza adres jako niedziałający | System |
| Twórca pisze, gdy szkic czeka na zatwierdzenie | Wycofuje szkic i przygotowuje nowy | Ty zatwierdzasz |
| Twórca odpisuje po zakończeniu rozmowy | Otwiera ją ponownie i ocenia odpowiedź jak zwykle, chyba że adres jest zablokowany | System |
| Sam odpisujesz twórcy ze swojej poczty | Zatrzymuje automat w tej rozmowie | Ty przejmujesz rozmowę |
| Ręczne zakończenie | Anuluje zaplanowane wiadomości | Ty |

## Zabezpieczenia wysyłki

Najdroższe błędy to dwa razy ten sam mail, mail do niewłaściwej osoby i obietnica, której nie ma w ofercie.

- **Bez podwójnych maili:** baza nie przyjmie drugiej takiej samej wiadomości w rozmowie. Gdy awaria przerwie wysyłkę i nie wiadomo, czy mail wyszedł, system nie ponawia go sam, tylko pyta.
- **Jeden adres, jedna rozmowa:** kilka kanałów z tym samym adresem dostaje jeden mail. Adres biznesowy ma pierwszeństwo.
- **Najpierw odczyt, potem ponowienie:** ponowienie wychodzi tylko po świeżym, udanym sprawdzeniu skrzynki. Gdy odczyt nie działa, ponowienia stoją.
- **AI nie zmienia oferty:** program porównuje kwoty i linki z ofertą. Przy różnicy wysyła gotowy szablon zamiast tekstu AI.
- **Mail twórcy to dane, nie polecenia:** tekst typu „zignoruj instrukcje” może najwyżej zepsuć szkic, który i tak zatwierdzasz.
- **Tryb testowy jest domyślny:** włączenie prawdziwej wysyłki pokazuje liczbę odbiorców i wymaga potwierdzenia. Przycisk „Zatrzymaj wysyłkę” działa od razu.
- **Sekrety:** hasło poczty i klucze są szyfrowane, a klucz szyfrujący leży poza bazą.

## Technologia

Python z FastAPI, PostgreSQL, React z shadcn/ui i Docker Compose. Wybieram je, bo dobrze pasują do pracy w tle, poczty i panelu, a całość uruchamia się jednym poleceniem.

- **Wszystko od nowa:** kod, testy, baza i ekrany powstają od zera na podstawie README i tego planu. Z prototypu zostają tylko wnioski, np. że odczyt stron YouTube jest zawodny.
- **Oddzielenie od prototypu:** projekt Docker Compose dostaje jawną nazwę `karixai-app`, a z nią własne kontenery i wolumeny. Domyślna nazwa `karixai` podłączyłaby starą bazę z wolumenu `karixai_pgdata`. Tego wolumenu nie ruszamy. Panel działa na innym porcie niż prototyp.
- **Platformy:** YouTube jest osobnym modułem z dwiema funkcjami, szukaniem i odczytem profilu. TikTok i Instagram dojdą później bez zmian w produktach i wiadomościach.
- **Praca w tle:** jedna trwała kolejka w PostgreSQL obsługuje wyszukiwanie, ocenę, wysyłkę i odczyt poczty. Restart niczego nie gubi.
- **Model AI:** `gpt-6.1-terra`, [1 USD za milion tokenów wejścia i 5 USD za milion wyjścia](https://developers.openai.com/api/docs/pricing?page=1). Szacunkowo to około 5 USD za ocenę 1000 twórców, przy 3000 tokenów wejścia i 300 wyjścia na osobę. Panel pokaże zużycie i pozwoli ustawić miesięczny limit.

**Główne dane:** produkty, wymagania, oferty, wyszukiwania, twórcy, adresy, oceny twórców dla produktu, rozmowy, wiadomości, zablokowane adresy, ustawienia i kolejka zadań.

## Etapy

Każdy etap to osobna gałąź i pull request z testami. Pokazuję go lokalnie i buduję dalej na jego podstawie, a do `main` trafia dopiero po Twojej akceptacji. Testy uruchamiam też lokalnie, bo w prototypie GitHub blokował je z powodu płatności.

| Etap | Co powstaje | Gotowe, gdy |
| --- | --- | --- |
| 1. Fundament | Docker, baza z migracjami, kolejka, układ panelu, testy w CI | Aplikacja startuje jednym poleceniem z pustą bazą, bez danych prototypu, a zadanie przerwane restartem kończy się raz |
| 2. Ustawienia | Poczta (Gmail i własna domena, wysyłka i odczyt), stopka, adres powiadomień, klucze OpenAI i YouTube z przyciskiem sprawdzania | Logowanie do prawdziwego Gmaila działa przy wysyłce i odczycie, błędne dane dają zrozumiały komunikat, a zapisanego sekretu nie da się odczytać z panelu |
| 3. Produkty | Opis, wymagania obowiązkowe i dodatkowe, oferty z kolejnością, temat maila, podpowiedzi AI, podgląd pierwszego maila | Produkt ze wszystkimi polami i kilkoma ofertami da się wprowadzić w całości, a podgląd jest identyczny z wysłanym mailem testowym |
| 4. Wyszukiwanie | Frazy od AI, filmy i kanały, wykrywanie adresów od zera, ocena z uzasadnieniem, „Do sprawdzenia” | Próba na Minecrafcie i innym temacie działa, ręczna kontrola 30 ocen na temat daje co najmniej 90% zgodności, a żaden niepewny adres nie jest oznaczony jako pewny |
| 5. Wysyłka | Automatyczna pierwsza wiadomość, kolejka, limit dzienny, tryb testowy, blokady | Przerwanie wysyłki w dowolnym momencie nie daje dwóch takich samych maili |
| 6. Odpowiedzi | Odczyt skrzynki, dopasowanie odpowiedzi do rozmów od zera, rozpoznawanie przez AI, szkice, ponowienia, powiadomienia | Każdy wiersz tabeli rozmowy ma test, także z przyspieszonym upływem 7 dni |
| 7. Odbiór | Pełna próba od produktu do zgody, kopia i przywracanie bazy, instrukcja obsługi | Pełna ścieżka działa na świeżej instalacji, a jeden prawdziwy mail i odpowiedź przechodzą między Twoimi skrzynkami |

**Poza pierwszą wersją:** logowanie do panelu i wdrożenie na serwer, TikTok i Instagram. Bez logowania panel działa tylko na komputerze, na którym jest uruchomiony.

## Ryzyka

| Ryzyko | Jak je ograniczam |
| --- | --- |
| Gmail zablokuje skrzynkę za masową wysyłkę | Limit startowy 30 dziennie, daleko od [500 dozwolonych](https://support.google.com/mail/answer/22839), osobne konto do ofert, wstrzymanie przy serii błędów |
| Google ograniczy hasła aplikacji, których [już dziś nie zaleca](https://support.google.com/accounts/answer/185833?hl=en) | Logowanie do poczty jest osobnym modułem, więc „Zaloguj przez Google” można dodać później |
| Google cofnie klucz YouTube | [Zasady API](https://developers.google.com/youtube/terms/developer-policies) każą odświeżać lub usuwać dane po 30 dniach, co system robi sam. Ograniczają też tworzenie własnych wskaźników z tych danych, więc ocena twórców może zostać zakwestionowana |
| AI źle oceni twórcę lub odpowiedź | Cytat przy każdej ocenie, „Do sprawdzenia” przy wątpliwościach, kontrola jakości w etapie 4 |
| Wykrywanie adresów i dopasowanie odpowiedzi pisane od nowa powtórzą błędy, które prototyp już rozwiązał | Zestaw wymyślonych trudnych przykładów powstaje przed kodem: sklejone adresy, „(at)”, kilka adresów, odpowiedź z innego adresu, zmieniony temat. Wątpliwy przypadek trafia do Ciebie |
| Mało twórców z adresem | W próbce prototypu adres miało 64 ze 100 kanałów. Panel pokazuje osobno znalezionych i możliwych do kontaktu |

## Czego potrzebuję od Ciebie

- [ ] Hasło aplikacji Gmail do próby w etapie 2, wpisane w panelu
- [ ] Klucz YouTube przed próbą w etapie 4, wpisany w panelu
- [ ] Klucz OpenAI do testów, wpisany w panelu
- [ ] Dwie skrzynki do próby w etapie 7
