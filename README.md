# Plan projektu

Głównym celem projektu jest automatyczne wyszukiwanie i kontaktowanie się z twórcami internetowymi w celu promocji różnych produktów. System ma być uniwersalny pod względem promowanych produktów i obsługiwanych platform. Początkowo skupiamy się na YouTube, z możliwością późniejszego rozszerzenia o TikToka, Instagram i inne platformy.

## 1. Produkty

- Dodawanie produktów wraz z opisem i charakterystyką:
  - Nazwa produktu.
  - Platforma (opcjonalnie).
  - Krótki opis.
  - Strona produktu.
  - Zwiastun lub materiał prezentujący produkt (opcjonalnie).
- Definiowanie wymagań wobec twórców:
  - Wymagana tematyka i rodzaj publikowanych treści.
  - Preferowany język materiałów.
  - Maksymalny czas od ostatniej publikacji.
  - Minimalna i maksymalna liczba subskrypcji/obserwujących.
  - Inne kryteria istotne dla produktu.
- Możliwość określenia kryteriów obowiązkowych i dodatkowych.
- AI może analizować opis produktu i pomagać w określaniu wymagań.
- Wymagania są zapisywane w produkcie i automatycznie wykorzystywane we wszystkich powiązanych wyszukiwaniach.
- **Oferty dla twórców:**
  - Możliwość zdefiniowania wielu ofert przypisanych do produktu.
  - Każda oferta posiada nazwę i treść wiadomości.
  - Możliwość dodawania, edytowania, usuwania i zmiany kolejności ofert.
  - Oferty są wykorzystywane kolejno podczas kontaktowania się z twórcą.
  - Pierwsza oferta jest automatycznie wykorzystywana w pierwszej wiadomości.
  - Przejście do kolejnej oferty wymaga zatwierdzenia przez użytkownika.
- Podgląd przykładowej pierwszej wiadomości e-mail z uwzględnieniem danych produktu, pierwszej oferty, zmiennych (np. nazwy kanału) oraz skonfigurowanej stopki.

## 2. Wyszukiwanie twórców

- Każde wyszukiwanie jest przypisane do istniejącego produktu.
- Wyszukiwanie bazuje na wymaganiach zapisanych w produkcie.
- Konfiguracja wyszukiwania obejmuje:
  - Nazwę wyszukiwania.
  - Frazy wyszukiwania – proponowane przez AI na podstawie produktu i jego wymagań, z możliwością ręcznej edycji.
  - Liczbę nowych twórców do sprawdzenia.
  - Dwa checkboxy: wyszukiwanie na podstawie filmów oraz wyszukiwanie bezpośrednio na podstawie kanałów.
- System zbiera dostępne informacje o znalezionych twórcach, sprawdza wymagania produktu i ocenia ich dopasowanie.
- Wyniki zawierają informację o spełnionych i niespełnionych kryteriach oraz uzasadnienie oceny.
- Twórcy spełniający wymagania produktu są automatycznie przekazywani do systemu wiadomości, który rozpoczyna proces kontaktu.

## 3. Ustawienia

### Poczta

- Podłączenie konta Gmail lub poczty we własnej domenie.
- Sprawdzenie poprawności połączenia.
- Możliwość stworzenia i edycji uniwersalnej stopki (podpisu) wykorzystywanej we wszystkich wysyłanych wiadomościach, niezależnie od etapu kontaktu.

### OpenAI API

- Konfiguracja klucza API (na podstawie zdjęć 3 i 4).
- Możliwość zapisania, zmiany i sprawdzenia poprawności klucza.

## 4. System wiadomości

Automatyczna obsługa kontaktu z twórcami na podstawie ofert zdefiniowanych w produkcie.

### Pierwsza wiadomość

- Automatyczne wysłanie pierwszej wiadomości do twórcy natychmiast po znalezieniu go przez wyszukiwanie i potwierdzeniu, że spełnia wymagania przypisanego produktu.
- Wiadomość wykorzystuje pierwszą ofertę przypisaną do produktu.
- Personalizacja wiadomości, np. nazwa kanału, nazwa produktu i opis.
- Automatyczne dołączenie skonfigurowanej stopki do wiadomości.
- Brak konieczności ręcznego zatwierdzania pierwszej wiadomości.

### Brak odpowiedzi

- Jeśli twórca nie odpowie w ciągu 7 dni, system automatycznie przygotowuje i wysyła ponowną wiadomość.
- AI lekko zmienia jej ton i sformułowanie, zachowując tę samą ofertę.
- Każda ponowna wiadomość zawiera skonfigurowaną stopkę.

### Odpowiedź twórcy

**Akceptacja oferty:**

- Zakończenie automatycznego procesu kontaktu.
- Powiadomienie użytkownika o akceptacji.

**Odmowa oferty:**

- AI analizuje odpowiedź twórcy.
- Przygotowuje propozycję odpowiedzi oraz przejścia do kolejnej oferty.
- Użytkownik musi zatwierdzić propozycję przed wysłaniem.
- Po zatwierdzeniu rozpoczyna się kolejny etap kontaktu z wykorzystaniem następnej oferty.
- Jeśli twórca nie odpowie w ciągu 7 dni, system automatycznie wysyła ponowną wiadomość z tą samą ofertą, lekko zmieniając jej ton.
- Po kolejnej odpowiedzi proces powtarza się: akceptacja kończy automat, a odmowa uruchamia propozycję kolejnej oferty wymagającą zatwierdzenia przez użytkownika.
- Każda wiadomość, również przygotowana przez AI lub wysyłana ponownie, zawiera skonfigurowaną stopkę.

### Zakończenie procesu

- Akceptacja jednej z ofert.
- Wyczerpanie dostępnych ofert.
- Ręczne zakończenie procesu przez użytkownika.
