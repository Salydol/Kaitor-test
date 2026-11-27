import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from './api.js'
import OfferSearch from './OfferSearch.jsx'
import { Spinner, offersWord, useConfirm } from './ui.jsx'

export default function Editor({ ktId, toast }) {
  const [camp, setCamp] = useState(null)
  const [err, setErr] = useState('')
  const [fetching, setFetching] = useState(false)
  const [showArchived, setShowArchived] = useState(true)
  const [modal, confirm] = useConfirm()

  useEffect(() => {
    api.campaign(ktId).then(setCamp).catch((e) => setErr(e.message))
  }, [ktId])

  const fetchStreams = async () => {
    const drafts = camp.streams.filter((s) => s.dirty).length
    if (drafts && !(await confirm({
      title: 'Загрузить потоки из Keitaro?',
      text: `Неопубликованные изменения (${drafts === 1 ? 'в 1 потоке' : `в ${drafts} потоках`}) будут отброшены: данные заменятся тем, что сейчас в Keitaro.`,
      ok: 'Загрузить и отбросить', danger: true,
    }))) return
    setFetching(true)
    try { setCamp(await api.fetchStreams(ktId)); toast('Потоки обновлены из Keitaro') } catch (e) { toast(e.message, 'err') }
    finally { setFetching(false) }
  }

  const replaceStream = useCallback((s, syncedAt) => setCamp((c) => ({
    ...c, synced_at: syncedAt || c.synced_at, streams: c.streams.map((x) => (x.id === s.id ? s : x)),
  })), [])

  if (err) return (
    <div className="card center-card">
      <h2>Кампания не открылась</h2>
      <p className="muted">{err}</p>
      <a className="btn ghost" href="#/">← Все кампании</a>
    </div>
  )
  if (!camp) return <div className="card"><div className="skeleton" /><div className="skeleton" /><div className="skeleton" /></div>

  return (
    <div className="editor">
      {modal}
      <a href="#/" className="back">← Все кампании</a>
      <div className="card head-card">
        <div className="grow">
          <div className="muted small mono">Keitaro #{camp.kt_id} · группа {camp.group || '—'}</div>
          <h1>{camp.name}</h1>
          {camp.url && (
            <div className="url mono">
              <span className="ellipsis">{camp.url}</span>
              <button className="icon-btn" title="Скопировать ссылку кампании" aria-label="Скопировать ссылку"
                onClick={() => navigator.clipboard?.writeText(camp.url).then(() => toast('Ссылка скопирована'), () => toast('Не удалось скопировать', 'err'))}>⧉</button>
            </div>
          )}
        </div>
        <div className="head-actions">
          <button className="btn primary w-fetch" onClick={fetchStreams} disabled={fetching}
            title="Заменить данные редактора тем, что сейчас в Keitaro">
            {fetching ? <><Spinner /> Загружаю…</> : '⟳ Загрузить из Keitaro'}
          </button>
          <a className="btn ghost" href={camp.kt_link} target="_blank" rel="noreferrer">Открыть в Keitaro ↗</a>
        </div>
      </div>

      <div className="howto">
        <b>Как это работает.</b> Изменения сначала сохраняются здесь как черновик — поток подсвечивается жёлтым.
        В Keitaro они попадают только по кнопке «Опубликовать». Доли делятся поровну; закреплённая 📌 доля при пересчёте не меняется.
        {camp.synced_at && <span className="muted"> Последняя синхронизация с Keitaro: {new Date(camp.synced_at).toLocaleString()}.</span>}
      </div>

      <label className="toggle"><input type="checkbox" checked={showArchived} onChange={(e) => setShowArchived(e.target.checked)} /> Показывать удалённые офферы (архив)</label>

      {camp.streams.map((s, i) => (
        <StreamCard key={s.id} index={i + 1} stream={s} onChange={replaceStream} toast={toast} confirm={confirm} showArchived={showArchived} />
      ))}
      {!camp.streams.length && <div className="card empty">В кампании нет потоков.</div>}
    </div>
  )
}

function StreamCard({ stream: s, index, onChange, toast, confirm, showArchived }) {
  const [busy, setBusy] = useState('')
  const lock = useRef(false)

  /** Runs one server action at a time per stream; returns true on success. */
  const run = async (key, fn, okMsg) => {
    if (lock.current) return false
    lock.current = true
    setBusy(key)
    try {
      const res = await fn()
      onChange(res, key === 'push' ? new Date().toISOString() : null)
      if (okMsg) toast(okMsg)
      return true
    } catch (e) { toast(e.message, 'err'); return false } finally { lock.current = false; setBusy('') }
  }

  if (!s.has_offers) {
    return (
      <div className="card stream bare">
        <div className="stream-head">
          <span className="pos">{index}</span>
          <div className="grow">
            <div className="sname">{s.name}</div>
            <div className="muted small">Поток без офферов (редирект или фильтр). Здесь он только показан — настраивается в Keitaro.</div>
          </div>
          <span className={`state ${s.state === 'active' ? 'on' : ''}`}>{s.state === 'active' ? 'активен' : 'выключен'}</span>
        </div>
      </div>
    )
  }

  const active = s.offers.filter((o) => o.status === 'active')
  const offers = s.offers.filter((o) => showArchived || o.status === 'active')
  const archived = s.offers.length - active.length
  const total = active.reduce((a, o) => a + o.share, 0)
  const zero = active.filter((o) => o.share === 0)
  const pinnedSum = active.filter((o) => o.pinned).reduce((a, o) => a + o.share, 0)
  const marks = Object.fromEntries(active.map((o) => [o.offer_id, 'уже в потоке']))
  const pushBlock = !active.length ? 'В потоке нет активных офферов — трафику некуда идти' : ''

  const doCancel = async () => {
    const ok = await confirm({ title: 'Отменить изменения?', text: 'Поток вернётся к состоянию, опубликованному в Keitaro. Добавленные офферы будут отвязаны.', ok: 'Отменить изменения', cancel: 'Оставить', danger: true })
    if (ok) run('cancel', () => api.cancel(s.id), 'Изменения отменены')
  }

  const doPush = async () => {
    if (zero.length && !(await confirm({
      title: 'Опубликовать с офферами без доли?',
      text: `${zero.map((o) => `#${o.offer_id}`).join(', ')} получат 0% и не будут получать трафик.`,
      ok: 'Всё равно опубликовать',
    }))) return
    run('push', () => api.push(s.id), 'Опубликовано в Keitaro')
  }

  return (
    <div className={`card stream ${s.dirty ? 'dirty' : ''}`}>
      <div className="stream-head">
        <span className="pos">{index}</span>
        <div className="grow">
          <div className="sname">{s.name} {s.dirty && <span className="badge warn">черновик</span>}</div>
          <div className="muted small">
            {offersWord(active.length)} · сумма {total}%{archived > 0 && ` · в архиве ${archived}`}
          </div>
        </div>
        {s.dirty && (
          <div className="row gap stream-actions">
            <button className="btn ghost" disabled={!!busy} onClick={doCancel}>{busy === 'cancel' ? <Spinner /> : null}Отменить</button>
            <button className="btn warn w-push" disabled={!!busy || !!pushBlock} title={pushBlock || 'Отправить изменения в Keitaro'} onClick={doPush}>
              {busy === 'push' ? <><Spinner /> Публикую…</> : 'Опубликовать в Keitaro'}
            </button>
          </div>
        )}
      </div>

      <div className="sharebar" aria-hidden="true">
        {active.map((o, i) => (
          <div key={o.offer_id} style={{ width: `${o.share}%` }} className={`seg c${i % 6}`} title={`${o.name}: ${o.share}%`} />
        ))}
      </div>

      {s.dirty && pushBlock && <div className="alert">{pushBlock}. Добавьте оффер или верните удалённый.</div>}
      {zero.length > 0 && (
        <div className="alert warn-alert">
          Офферу {zero.map((o) => `#${o.offer_id}`).join(', ')} не осталось доли: закреплённые офферы занимают {pinnedSum}%.
          Открепите 📌 или уменьшите закреплённую долю.
        </div>
      )}

      <table className="otable">
        <colgroup><col /><col className="col-share" /><col className="col-actions" /></colgroup>
        <thead><tr><th>Оффер</th><th className="r">Доля</th><th className="r">Действия</th></tr></thead>
        <tbody>
          {offers.map((o) => (
            <OfferRow key={o.offer_id} o={o} busy={busy}
              colorIdx={active.findIndex((a) => a.offer_id === o.offer_id)}
              maxShare={100 - (pinnedSum - (o.pinned ? o.share : 0))}
              onRemove={() => run(`rm${o.offer_id}`, () => api.removeOffer(s.id, o.offer_id))}
              onRestore={() => run(`rs${o.offer_id}`, () => api.restoreOffer(s.id, o.offer_id))}
              onPin={(pinned, share) => run(`pin${o.offer_id}`, () => api.pin(s.id, o.offer_id, pinned, share))} />
          ))}
        </tbody>
      </table>

      <div className="add-row">
        <span className="add-label">{busy === 'add' ? <Spinner /> : '+'}</span>
        <OfferSearch value={null} clearOnPick marks={marks} disabled={busy === 'add'}
          placeholder="Добавить оффер: ID или название, выберите из списка"
          onChange={(o) => o && run('add', () => api.addOffer(s.id, o.id), `Оффер #${o.id} добавлен в черновик`)} />
      </div>
    </div>
  )
}

function OfferRow({ o, busy, colorIdx, maxShare, onRemove, onRestore, onPin }) {
  const [edit, setEdit] = useState(null)
  const done = useRef(false)
  const removed = o.status === 'removed'
  const mine = busy && busy.endsWith(String(o.offer_id))

  const v = edit === null ? null : Number(edit)
  const editErr = edit === null ? '' : edit === '' || !Number.isInteger(v) || v < 0 || v > 100
    ? 'Целое от 0 до 100' : v > maxShare ? `Максимум ${maxShare}%: остальное закреплено` : ''

  const startEdit = () => { done.current = false; setEdit(String(o.share)) }
  const commit = () => {
    if (done.current) return
    if (editErr) return
    done.current = true
    setEdit(null)
    if (v !== o.share || !o.pinned) onPin(true, v)
  }
  const abort = () => { done.current = true; setEdit(null) }

  return (
    <tr className={`${removed ? 'removed' : ''} ${o.changed ? 'changed' : ''} ${!removed && o.share === 0 ? 'zero' : ''}`}>
      <td>
        <div className="oname">
          {!removed && <i className={`sw c${colorIdx % 6}`} />}
          <span className="mono muted">#{o.offer_id}</span>
          <span className="otitle">{o.name}</span>
          {removed && <span className="badge">в архиве</span>}
          {!removed && o.unpublished && <span className="badge warn">новый</span>}
          {!removed && !o.unpublished && o.changed && <span className="badge warn">изменён</span>}
          {removed && o.changed && <span className="badge warn">будет удалён</span>}
        </div>
      </td>
      <td className="r share">
        {edit !== null ? (
          <div className="share-edit">
            <input className={`input xs ${editErr ? 'bad' : ''}`} type="number" min="0" max={maxShare} step="1" autoFocus value={edit}
              aria-label="Доля оффера в процентах"
              onChange={(e) => setEdit(e.target.value)}
              onBlur={() => (editErr ? abort() : commit())}
              onKeyDown={(e) => { if (e.key === 'Enter') commit(); if (e.key === 'Escape') abort() }} />
            {editErr && <div className="share-err">{editErr}</div>}
          </div>
        ) : (
          <button className={`share-btn ${o.pinned ? 'pinned' : ''}`} disabled={removed || !!busy}
            title={removed ? '' : 'Нажмите, чтобы задать долю вручную (она закрепится)'} onClick={startEdit}>
            {o.pinned && '📌 '}{o.share}%
          </button>
        )}
      </td>
      <td className="r actions">
        {mine && <Spinner />}
        {removed ? (
          <button className="btn sm ghost" disabled={!!busy} onClick={onRestore}>↺ Вернуть</button>
        ) : (
          <>
            <button className={`btn sm ${o.pinned ? 'pin-on' : 'ghost'}`} disabled={!!busy} onClick={() => onPin(!o.pinned, null)}
              title={o.pinned ? 'Снять закрепление: доля снова будет пересчитываться' : 'Закрепить текущую долю'}>
              {o.pinned ? 'Открепить' : 'Закрепить'}
            </button>
            <button className="btn sm danger" disabled={!!busy} onClick={onRemove} title="Убрать из потока (останется в архиве)">Удалить</button>
          </>
        )}
      </td>
    </tr>
  )
}
