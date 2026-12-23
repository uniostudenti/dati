#!/usr/bin/env python3
"""Prepara la cartella da pubblicare su https://unioapp.it/dati/

Copia dal server dell'app i file pubblici che l'app legge, scaricando solo quelli cambiati.
Un file che non arriva o che non è JSON valido non sostituisce mai quello buono di prima.
Uso: python3 raccogli.py <cartella>   (la cartella può contenere già i file del giro precedente)
"""
import concurrent.futures, gzip, hashlib, json, os, re, sys, time, urllib.error, urllib.request

SERVER = os.environ.get('UNIO_SERVER', 'https://fpngzvadezjcqvnfzcfk.supabase.co/storage/v1/object/public/orari/')
SINGOLI = ['notizie/notizie.json', 'bandi/bandi.json', 'eventi/eventi.json', 'eventi-citta/eventi-citta.json',
           'unipi-orari/unipi-orari.json', 'promemoria/promemoria.json', 'scioperi/scioperi.json', 'tasse/tasse.json', 'luoghi/luoghi.json']
FISSI = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fissi')   # elenchi scritti a mano e riletti da una persona (gli sconti)
PAGINE = {'index.html': '<!doctype html><title>UNIO</title><meta http-equiv="refresh" content="0;url=/">\n',
          '404.html': '<!doctype html><title>Non trovato</title>\n'}
PAUSA = float(os.environ.get('UNIO_PAUSA', 5))


def scarica(nome, vecchio=None):
    """Contenuto del file sul server, oppure None se è uguale a quello vecchio (il server lo riconosce dall'impronta MD5)."""
    testate = {'Accept-Encoding': 'gzip'}
    if vecchio is not None:
        testate['If-None-Match'] = f'"{hashlib.md5(vecchio).hexdigest()}"'
    for giro in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(SERVER + nome, headers=testate), timeout=60) as r:
                dati = r.read()
                if r.headers.get('Content-Encoding') == 'gzip':
                    dati = gzip.decompress(dati)
            json.loads(dati)
            return None if dati == vecchio else dati
        except urllib.error.HTTPError as e:
            if e.code == 304:
                return None
            if e.code in (400, 404):   # il server risponde 400 quando un file non esiste
                raise FileNotFoundError(f'{nome} non c\'è sul server') from None
            errore = e
        except (OSError, EOFError, ValueError) as e:
            errore = e
        if giro < 2:
            time.sleep(PAUSA * (giro + 1))
    raise RuntimeError(f'{nome}: {errore}')


class Cartella:
    def __init__(self, radice):
        self.radice, self.cambiati, self.problemi = radice, [], []

    def leggi(self, nome):
        try:
            with open(os.path.join(self.radice, nome), 'rb') as f:
                return f.read()
        except FileNotFoundError:
            return None

    def scrivi(self, nome, dati):
        dove = os.path.join(self.radice, nome)
        os.makedirs(os.path.dirname(dove), exist_ok=True)
        with open(dove, 'wb') as f:
            f.write(dati)
        self.cambiati.append(nome)

    def aggiorna(self, nome):
        """False se il file non si è potuto leggere: resta quello di prima e si riprova al giro dopo."""
        try:
            nuovo = scarica(nome, self.leggi(nome))
        except (FileNotFoundError, RuntimeError) as e:
            self.problemi.append(str(e))
            return isinstance(e, FileNotFoundError)
        if nuovo is not None:
            self.scrivi(nome, nuovo)
        return True


def fissi(cartella):
    """I file della cartella fissi/ di questo repository escono con lo stesso percorso: non passano dal server."""
    for dove, _, file in os.walk(FISSI):
        for f in file:
            with open(os.path.join(dove, f), 'rb') as x:
                dati = x.read()
            nome = os.path.relpath(os.path.join(dove, f), FISSI).replace(os.sep, '/')
            try:
                json.loads(dati)
            except ValueError as e:
                cartella.problemi.append(f'fissi/{nome}: {e}')
                continue
            if cartella.leggi(nome) != dati:
                cartella.scrivi(nome, dati)


def bus(cartella):
    """versione.json esce solo insieme al file di orari che nomina. Il file precedente resta un altro giro, per chi sta scaricando adesso."""
    vecchia = cartella.leggi('bus/versione.json')
    try:
        nuova = scarica('bus/versione.json', vecchia)
        if nuova is None:
            return
        file = json.loads(nuova).get('file2', '')
        if not re.fullmatch(r'[\w-]{1,80}\.json', file):
            raise RuntimeError('bus/versione.json non nomina il file leggero')
        if cartella.leggi('bus/' + file) is None:
            cartella.scrivi('bus/' + file, scarica('bus/' + file))
    except (FileNotFoundError, RuntimeError) as e:
        cartella.problemi.append(str(e))
        return
    cartella.scrivi('bus/versione.json', nuova)
    prima = json.loads(vecchia).get('file2') if vecchia else None
    for altro in os.listdir(os.path.join(cartella.radice, 'bus')):
        if altro not in ('versione.json', file, prima):
            os.remove(os.path.join(cartella.radice, 'bus', altro))


def corsi(cartella, stato):
    """Appelli e docenti: un file per corso. Si riguardano solo quando il server dice che c'è stato un giro nuovo."""
    prima = json.loads(cartella.leggi('stato.json') or b'{}')
    fatti = {}
    for fonte, dove in (('promemoria', 'esami'), ('docenti', 'docenti')):
        if stato.get(fonte, {}).get('aggiornato') != prima.get(fonte, {}).get('aggiornato'):
            fatti[fonte] = dove
    if not fatti:
        return {}
    codici = sorted(c for c in json.loads(scarica('promemoria/stato.json')).get('esami', {}) if re.fullmatch(r'[\w-]{1,20}', c))
    if len(codici) < 100:
        raise RuntimeError(f'elenco dei corsi troppo corto: {len(codici)}')
    with concurrent.futures.ThreadPoolExecutor(8) as squadra:
        for fonte, dove in fatti.items():
            esiti = list(squadra.map(cartella.aggiorna, [f'{dove}/{c}.json' for c in codici]))
            fatti[fonte] = all(esiti)
    return fatti


def main(radice):
    cartella = Cartella(radice)
    for nome, testo in PAGINE.items():
        if cartella.leggi(nome) != testo.encode():
            cartella.scrivi(nome, testo.encode())
    for nome in SINGOLI:
        cartella.aggiorna(nome)
    fissi(cartella)
    bus(cartella)
    # stato.json dice quando è stata aggiornata ogni fonte: chi non è arrivato tutto si riprova al giro dopo
    vecchio = json.loads(cartella.leggi('stato.json') or b'{}')
    try:
        stato = json.loads(scarica('stato.json'))
        fatti = corsi(cartella, stato)
        for fonte, tutto in fatti.items():
            if not tutto:
                stato[fonte] = vecchio.get(fonte, {})
        cambiati = list(cartella.cambiati)
        if stato != vecchio:
            cartella.scrivi('stato.json', json.dumps(stato, ensure_ascii=False, indent=1).encode())
    except (FileNotFoundError, RuntimeError) as e:
        cartella.problemi.append(str(e))
        cambiati = cartella.cambiati
    pubblica = bool(cambiati) or os.environ.get('GITHUB_EVENT_NAME', 'schedule') != 'schedule'   # lanciato a mano: pubblica comunque
    quanti = sum(len(f) for _, _, f in os.walk(radice))
    if quanti < 100:   # senza i file di prima e con il server fermo: meglio lasciare online quello che c'è
        cartella.problemi.append(f'solo {quanti} file: non pubblico')
        pubblica = False
    for p in cartella.problemi:
        print('::warning::' + p)
    print(f'{len(cambiati)} file cambiati:', ', '.join(cambiati[:20]) + (' …' if len(cambiati) > 20 else ''))
    if 'GITHUB_OUTPUT' in os.environ:
        with open(os.environ['GITHUB_OUTPUT'], 'a') as f:
            f.write(f'pubblica={"si" if pubblica else "no"}\n')


if __name__ == '__main__':
    main(sys.argv[1])
