async function req(method, path, body) {
  const r = await fetch(`/api${path}`, {
    method,
    headers: body ? { 'Content-Type': 'application/json' } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  })
  const data = r.status === 204 ? null : await r.json().catch(() => null)
  if (!r.ok) {
    const d = data?.detail
    throw new Error(Array.isArray(d) ? d.map((x) => x.msg).join('; ') : d || `Ошибка ${r.status}`)
  }
  return data
}

export const api = {
  campaigns: () => req('GET', '/campaigns'),
  createCampaign: (b) => req('POST', '/campaigns', b),
  campaign: (id) => req('GET', `/campaigns/${id}`),
  fetchStreams: (id) => req('POST', `/campaigns/${id}/fetch`),
  countries: () => req('GET', '/countries'),
  offers: (q) => req('GET', `/offers?q=${encodeURIComponent(q)}`),
  addOffer: (sid, offer_id) => req('POST', `/streams/${sid}/offers`, { offer_id }),
  removeOffer: (sid, oid) => req('DELETE', `/streams/${sid}/offers/${oid}`),
  restoreOffer: (sid, oid) => req('POST', `/streams/${sid}/offers/${oid}/restore`),
  pin: (sid, oid, pinned, share) => req('PUT', `/streams/${sid}/offers/${oid}/pin`, { pinned, share }),
  push: (sid) => req('POST', `/streams/${sid}/push`),
  cancel: (sid) => req('POST', `/streams/${sid}/cancel`),
}
