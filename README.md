# Dati di UNIO

Orari dei bus, notizie, eventi, appelli e contatti dei docenti che l'app [UNIO](https://unioapp.it) mostra agli studenti di Pisa.
Escono da `https://unioapp.it/dati/`.

Sono solo informazioni già pubbliche, raccolte ogni giorno dalle fonti ufficiali. Qui non c'è nessun dato di chi usa l'app.

`raccogli.py` ogni ora copia dal server dell'app i file cambiati, `pubblica.yml` li mette online con GitHub Pages.
Se un file non arriva resta online quello di prima. Se il sito non risponde, l'app legge dal suo server.
