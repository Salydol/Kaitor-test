import { useCallback, useEffect, useMemo, useState } from 'react'
import { api } from './api.js'
import OfferSearch from './OfferSearch.jsx'
import Editor from './Editor.jsx'
import { Spinner, countryName } from './ui.jsx'

function useHash() {
  const [hash, setHash] = useState(location.hash)
  useEffect(() => {
    const f = () => setHash(location.hash)
    addEventListener('hashchange', f)
    return () => removeEventListener('hashchange', f)
  }, [])
  return hash
}

function useToast() {
  const [toast, setToast] = useState(null)
  const show = useCallback((text, kind = 'ok') => {
    const id = Date.now() + Math.random()
    setToast({ text, kind, id })
    setTimeout(() => setToast((t) => (t && t.id === id ? null : t)), kind === 'err' ? 6000 : 3000)
  }, [])
  const node = toast && (
    <div key={toast.id} className={`toast ${toast.kind}`} role="status" onClick={() => setToast(null)}>{toast.text}</div>
  )
  return [node, show]
}

export default function App() {
  const hash = useHash()
  const m = hash.match(/^#\/campaign\/(\d+)/)
  const [toastNode, toast] = useToast()

  return (
    <div className="app">
      <header className="topbar">
        <a href="#/" className="brand"><span className="logo">K</span> Kaitor <span className="muted">· редактор кампаний Keitaro</span></a>
      </header>
      <main className="main">
        {m ? <Editor key={m[1]} ktId={Number(m[1])} toast={toast} /> : <Campaigns toast={toast} />}
      </main>
      {toastNode}
    </div>
  )
}

function Campaigns({ toast }) {
  const [list, setList] = useState(null)
  const [err, setErr] = useState('')
  const [q, setQ] = useState('')
  const [loading, setLoading] = useState(true)

  const load = useCallback(() => {
    setErr(''); setLoading(true)
    api.campaigns().then(setList).catch((e) => setErr(e.message)).finally(() => setLoading(false))
  }, [])
  useEffect(load, [load])

  const shown = (list || []).filter((c) => !q || c.name.toLowerCase().includes(q.toLowerCase()) || String(c.kt_id) === q.trim())
  const names = useMemo(() => new Set((list || []).map((c) => c.name.trim().toLowerCase())), [list])

  return (
    <div className="grid2">
      <CreateCampaign toast={toast} existingNames={names} onCreated={(c) => { location.hash = `#/campaign/${c.kt_id}` }} />
      <section className="card">
        <div className="card-head">
          <h2>Кампании {list && <span className="muted count">{list.length}</span>}</h2>
          <div className="row gap">
            <input className="input sm" placeholder="Поиск по имени или ID" value={q} onChange={(e) => setQ(e.target.value)} />
            <button className="btn ghost" onClick={load} disabled={loading}>{loading ? <Spinner /> : '⟳'} Обновить</button>
          </div>
        </div>
        {err && <div className="alert">{err}</div>}
        {!list && !err && <><div className="skeleton" /><div className="skeleton" /><div className="skeleton" /></>}
        {list && !list.length && <div className="empty">Кампаний пока нет. Создайте первую в форме «Новая кампания».</div>}
        {list && list.length > 0 && !shown.length && <div className="empty">По запросу «{q}» ничего не найдено.</div>}
        <div className="clist">
          {shown.map((c) => (
            <a key={c.kt_id} className="citem" href={`#/campaign/${c.kt_id}`}>
              <span className="mono muted">#{c.kt_id}</span>
              <span className="cname">{c.name}</span>
              <span className="cmeta">
                {c.has_drafts && <span className="badge warn" title="Есть изменения, которые ещё не опубликованы в Keitaro">черновик</span>}
                <span className="chip" title="Группа в Keitaro">{c.group || 'без группы'}</span>
                <span className={`state ${c.state === 'active' ? 'on' : ''}`}>{c.state === 'active' ? 'активна' : 'выключена'}</span>
              </span>
              <span className="arrow">→</span>
            </a>
          ))}
        </div>
      </section>
    </div>
  )
}

const splitGeo = (s) => [...new Set(s.split(/[\s,;]+/).map((x) => x.trim().toUpperCase()).filter(Boolean))]

function CreateCampaign({ onCreated, toast, existingNames }) {
  const [name, setName] = useState('')
  const [geo, setGeo] = useState('')
  const [offer, setOffer] = useState(null)
  const [offerTouched, setOfferTouched] = useState(false)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [tried, setTried] = useState(false)
  const [countries, setCountries] = useState(null)

  useEffect(() => { api.countries().then((l) => setCountries(new Set(l))).catch(() => {}) }, [])

  const codes = splitGeo(geo)
  const isValid = (c) => (countries ? countries.has(c) : /^[A-Z]{2}$/.test(c))
  const badGeo = codes.filter((c) => !isValid(c))

  const errors = {
    name: !name.trim() ? 'Введите название кампании' : '',
    geo: !codes.length ? 'Укажите хотя бы одну страну' : badGeo.length ? `Неизвестный код: ${badGeo.join(', ')}. Нужен двухбуквенный ISO-код, например AU, RO, MX` : '',
    offer: !offer ? 'Выберите оффер из выпадающего списка' : '',
  }
  const dupName = name.trim() && existingNames.has(name.trim().toLowerCase())
  const show = (k) => (tried || (k === 'geo' && geo) || (k === 'offer' && offerTouched)) && errors[k]

  const submit = async (e) => {
    e.preventDefault()
    setTried(true)
    if (busy || errors.name || errors.geo || errors.offer) return
    setBusy(true); setErr('')
    try {
      const c = await api.createCampaign({ name: name.trim(), geo: codes, offer_id: offer.id })
      toast(`Кампания «${c.name}» создана в Keitaro`)
      onCreated(c)
    } catch (e2) { setErr(e2.message) } finally { setBusy(false) }
  }

  return (
    <form className="card create" onSubmit={submit} noValidate>
      <div>
        <h2>Новая кампания</h2>
        <p className="muted small">Будет создано 2 потока: посетители из указанных стран уходят на google.com, все остальные — на выбранный оффер.</p>
      </div>
      <label className="field"><span>Название</span>
        <input className={`input ${show('name') ? 'bad' : ''}`} value={name} onChange={(e) => setName(e.target.value)} placeholder="Например, MX beauty test" maxLength={255} />
        {show('name') && <em className="ferr">{errors.name}</em>}
        {!show('name') && dupName && <em className="fwarn">Кампания с таким названием уже есть — будет создана ещё одна.</em>}
      </label>
      <label className="field"><span>Страны → google.com</span>
        <input className={`input ${show('geo') ? 'bad' : ''}`} value={geo} onChange={(e) => setGeo(e.target.value)} placeholder="MX, AU, RO" />
        {codes.length > 0 && (
          <div className="chips">
            {codes.map((c) => (
              <span key={c} className={`chip ${isValid(c) ? 'accent' : 'danger'}`} title={isValid(c) ? countryName(c) : 'Неизвестный код'}>
                {c}{isValid(c) && <span className="muted"> · {countryName(c)}</span>}
              </span>
            ))}
          </div>
        )}
        {show('geo') ? <em className="ferr">{errors.geo}</em> : <em className="fhint">Через запятую или пробел</em>}
      </label>
      <div className="field"><label htmlFor="new-offer"><span>Оффер для остальных</span></label>
        <OfferSearch id="new-offer" value={offer} onChange={(o) => { setOffer(o); setOfferTouched(true) }} invalid={!!show('offer')} />
        {show('offer') ? <em className="ferr">{errors.offer}</em> : <em className="fhint">{offer ? `Выбран #${offer.id}` : 'Начните вводить ID или название и выберите из списка'}</em>}
      </div>
      {err && <div className="alert">{err}</div>}
      <button className="btn primary block" disabled={busy}>{busy ? <><Spinner /> Создаю в Keitaro…</> : 'Создать кампанию'}</button>
    </form>
  )
}
