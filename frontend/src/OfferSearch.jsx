import { useEffect, useRef, useState } from 'react'
import { api } from './api.js'

/**
 * Autocomplete over the Keitaro offer catalog (proxied and cached by our backend).
 * `marks` = {offerId: 'текст'}: such offers are listed but disabled with that note (e.g. "уже в потоке").
 */
export default function OfferSearch({ value, onChange, placeholder = 'ID или название оффера', marks = {}, invalid, disabled, clearOnPick, id }) {
  const [q, setQ] = useState(value ? value.name : '')
  const [items, setItems] = useState([])
  const [open, setOpen] = useState(false)
  const [hi, setHi] = useState(0)
  const [loading, setLoading] = useState(false)
  const box = useRef(null)

  useEffect(() => { setQ(value ? value.name : '') }, [value])

  useEffect(() => {
    if (!open) return
    setLoading(true)
    const t = setTimeout(() => {
      api.offers(q).then((r) => {
        setItems(r)
        setHi(Math.max(0, r.findIndex((o) => !marks[o.id])))
      }).catch(() => setItems([])).finally(() => setLoading(false))
    }, 150)
    return () => clearTimeout(t)
  }, [q, open]) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    const close = (e) => box.current && !box.current.contains(e.target) && setOpen(false)
    document.addEventListener('mousedown', close)
    return () => document.removeEventListener('mousedown', close)
  }, [])

  const pick = (o) => {
    if (!o || marks[o.id]) return
    onChange(o)
    setQ(clearOnPick ? '' : o.name)
    setOpen(false)
  }

  const move = (dir) => setHi((h) => {
    for (let i = h + dir; i >= 0 && i < items.length; i += dir) if (!marks[items[i].id]) return i
    return h
  })

  const onKey = (e) => {
    if (e.key === 'ArrowDown') { e.preventDefault(); if (!open) setOpen(true); else move(1) }
    if (e.key === 'ArrowUp') { e.preventDefault(); move(-1) }
    if (e.key === 'Enter' && open) { e.preventDefault(); pick(items[hi]) }
    if (e.key === 'Escape') setOpen(false)
  }

  return (
    <div className="ac" ref={box}>
      <input
        id={id}
        className={`input ${invalid ? 'bad' : ''}`}
        value={q}
        disabled={disabled}
        placeholder={placeholder}
        autoComplete="off"
        onFocus={() => setOpen(true)}
        onKeyDown={onKey}
        onChange={(e) => { setQ(e.target.value); setOpen(true); if (value) onChange(null) }}
      />
      {open && !disabled && (
        <div className="ac-list" role="listbox">
          {loading && !items.length && <div className="ac-empty">Ищу…</div>}
          {!loading && !items.length && <div className="ac-empty">В Keitaro нет оффера по запросу «{q}»</div>}
          {items.map((o, i) => (
            <div key={o.id} role="option" aria-disabled={!!marks[o.id]}
              className={`ac-item ${i === hi ? 'hi' : ''} ${marks[o.id] ? 'off' : ''}`}
              onMouseEnter={() => !marks[o.id] && setHi(i)} onMouseDown={(e) => { e.preventDefault(); pick(o) }}>
              <span className="mono muted">#{o.id}</span>
              <span className="ac-name" title={o.name}>{o.name}</span>
              {marks[o.id] && <span className="chip sm">{marks[o.id]}</span>}
              {o.country?.length > 0 && <span className="chip sm">{o.country.join(', ')}</span>}
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
