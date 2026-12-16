"""Logika biznesowa aplikacji, oddzielona od HTTP.

Podział odpowiedzialności:

    routers/            HTTP: odbiera dane, wywołuje usługi, zamienia wyjątki na kody
    services/parkings   operacje z bazą: kupno, sprawdzenie i anulowanie postoju
    services/pricing    czyste obliczenia: cena, koniec postoju, zwrot (bez bazy)

Routery nie liczą i nie piszą zapytań. Usługi nie wiedzą nic o HTTP.
"""
