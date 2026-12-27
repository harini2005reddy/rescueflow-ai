import { useEffect, useMemo, useRef, useState } from 'react'
import axios from 'axios'
import {
  Activity, AlertCircle,   Bot, CheckCircle2, ChevronLeft, ChevronRight, CircleDollarSign,
  LayoutDashboard, LifeBuoy, Loader2, MessageSquare,
  Package, RefreshCw, Search, Send, Settings, ShieldCheck,
  Truck, Users, X
} from 'lucide-react'
import {
  Bar, BarChart, CartesianGrid, ResponsiveContainer,
  Tooltip, XAxis, YAxis
} from 'recharts'
import './App.css'

type NDR = {
  ndr_id: string
  awb: string
  brand: string
  reason_code: string
  courier_remark?: string
  attempt_no: number
  attempted_at: string
  payment_mode: string
  cod_amount: number
  customer: {
    name: string
    phone: string
    preferred_language?: string | null
  }
  address: {
    line1: string
    city: string
    pincode: string
  }
  items?: { name: string; qty: number }[]
}

type ConversationMessage = {
  id?: number
  role: string
  content: string
  created_at?: string
}

type TimelineEvent = {
  id: string
  event_type: string
  title: string
  description: string
  status: string
  created_at: string | null
}

type Conversation = {
  conversation_id: number
  awb: string
  status: string
  current_state: string
  language?: string
  messages?: ConversationMessage[]
  handover_reason?: string | null
}

type OperationsConversation = {
  conversation_id: number
  awb: string
  customer_name: string
  status: string
  current_state: string
  language: string
  handover_reason?: string | null
  assigned_to?: string | null
  latest_message?: string | null
}

const api = axios.create({ baseURL: '' })

function money(value: number) {
  return new Intl.NumberFormat('en-IN', {
    style: 'currency', currency: 'INR', maximumFractionDigits: 0
  }).format(value || 0)
}

function App() {
  const [records, setRecords] = useState<NDR[]>([])
  const [status, setStatus] = useState<'open' | 'closed'>('open')
  const [page, setPage] = useState(1)
  const [total, setTotal] = useState(0)
  const [search, setSearch] = useState('')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [selected, setSelected] = useState<NDR | null>(null)
  const [conversation, setConversation] = useState<Conversation | null>(null)
  const [message, setMessage] = useState('')
  const [sending, setSending] = useState(false)
  const [creating, setCreating] = useState(false)
  const [notice, setNotice] = useState('')
  const [activeTab, setActiveTab] = useState<'overview' | 'ndr' | 'conversations' | 'human' | 'analytics'>('overview')
  const [opsConversations, setOpsConversations] = useState<OperationsConversation[]>([])
  const [opsLoading, setOpsLoading] = useState(false)
  const [opsSelected, setOpsSelected] = useState<Conversation | null>(null)
  const opsDetailRef = useRef<HTMLElement | null>(null)
  const [timelineEvents, setTimelineEvents] = useState<TimelineEvent[]>([])
  const [timelineLoading, setTimelineLoading] = useState(false)
  const [agentMessage, setAgentMessage] = useState('')
  const [agentBusy, setAgentBusy] = useState(false)
  const [analytics, setAnalytics] = useState<any>(null)
  const [analyticsLoading, setAnalyticsLoading] = useState(false)
  const [analyticsError, setAnalyticsError] = useState('')


  useEffect(() => {
    if (opsSelected) {
      opsDetailRef.current?.scrollIntoView({
        behavior: 'smooth',
        block: 'start'
      })
    }
  }, [opsSelected])

  async function loadNdrs(nextPage = page, nextStatus = status) {
    setLoading(true)
    setError('')
    try {
      const response = await api.get('/api/ndr', {
        params: {
          status: nextStatus,
          page: nextPage,
          per_page: 10,
          awb: search.trim() || undefined,
        }
      })
      setRecords(response.data.data || [])
      setTotal(response.data.total || 0)
      setPage(nextPage)
    } catch (err) {
      setError(axios.isAxiosError(err)
        ? err.response?.data?.detail || err.message
        : 'Unable to load NDR records.')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    const timer = window.setTimeout(() => {
      void loadNdrs(1, status)
    }, 400)

    return () => window.clearTimeout(timer)
  }, [status, search])

  const filtered = records

  const codTotal = records.reduce((sum, item) => sum + (item.cod_amount || 0), 0)
  const reasons = useMemo(() => {
    const counts = new Map<string, number>()
    records.forEach(item => {
      const key = (item.reason_code || 'OTHER').replaceAll('_', ' ')
      counts.set(key, (counts.get(key) || 0) + 1)
    })
    return [...counts.entries()]
      .map(([reason, count]) => ({ reason, count }))
      .sort((a, b) => b.count - a.count)
      .slice(0, 5)
  }, [records])

  async function startConversation(item: NDR) {
    setCreating(true)
    setNotice('')
    setConversation(null)
    try {
      const response = await api.post('/api/conversations', {
        awb: item.awb,
        customer_name: item.customer.name,
        ndr_reason: item.reason_code
      })
      const id = response.data.conversation_id
      const detail = await api.get(`/api/conversations/${id}`)
      setConversation({
        ...detail.data,
        conversation_id: id,
        awb: item.awb
      })
      setNotice('AI conversation created successfully.')
    } catch (err) {
      setNotice(axios.isAxiosError(err)
        ? err.response?.data?.detail || err.message
        : 'Could not create conversation.')
    } finally {
      setCreating(false)
    }
  }

  async function sendMessage() {
    if (!conversation || !message.trim() || sending) return
    const text = message.trim()
    setSending(true)
    setMessage('')
    setConversation(current => current ? {
      ...current,
      messages: [...(current.messages || []), {
        role: 'customer', content: text
      }]
    } : null)

    try {
      await api.post(
        `/api/conversations/${conversation.conversation_id}/messages`,
        { text }
      )
      const detail = await api.get(
        `/api/conversations/${conversation.conversation_id}`
      )
      setConversation({
        ...detail.data,
        conversation_id: conversation.conversation_id,
        awb: conversation.awb
      })
    } catch (err) {
      setNotice(axios.isAxiosError(err)
        ? err.response?.data?.detail || err.message
        : 'Message could not be processed.')
      const detail = await api.get(
        `/api/conversations/${conversation.conversation_id}`
      ).catch(() => null)
      if (detail) setConversation({
        ...detail.data,
        conversation_id: conversation.conversation_id,
        awb: conversation.awb
      })
    } finally {
      setSending(false)
    }
  }


  async function loadOperationsConversations() {
    setOpsLoading(true)
    try {
      const response = await api.get('/api/conversations', {
        params: { per_page: 100 }
      })
      setOpsConversations(response.data.items || [])
    } catch (err) {
      setNotice(axios.isAxiosError(err)
        ? err.response?.data?.detail || err.message
        : 'Unable to load conversations.')
    } finally {
      setOpsLoading(false)
    }
  }

  async function openOperationsConversation(item: OperationsConversation) {
    setTimelineLoading(true)
    setTimelineEvents([])
    try {
      const response = await api.get(
        `/api/conversations/${item.conversation_id}`
      )
      setOpsSelected({
        ...response.data,
        conversation_id: item.conversation_id,
        awb: item.awb
      })

      try {
        const timelineResponse = await api.get(
          `/api/shipments/${item.awb}/timeline`
        )
        setTimelineEvents(timelineResponse.data.events || [])
      } catch {
        setTimelineEvents([])
        setNotice('Conversation loaded, but its shipment timeline could not be loaded.')
      }
    } catch {
      setNotice('Unable to load conversation details.')
    } finally {
      setTimelineLoading(false)
    }
  }

  async function takeoverOperationsConversation() {
    if (!opsSelected) return
    setAgentBusy(true)
    try {
      await api.post(
        `/api/conversations/${opsSelected.conversation_id}/takeover`,
        { agent_name: 'Operations Team' }
      )
      await openOperationsConversation({
        conversation_id: opsSelected.conversation_id,
        awb: opsSelected.awb,
        customer_name: 'Customer',
        status: 'human_handover',
        current_state: 'human_handover',
        language: opsSelected.language || 'english'
      })
      await loadOperationsConversations()
      setNotice('Conversation assigned to Operations Team.')
    } catch (err) {
      setNotice(axios.isAxiosError(err)
        ? err.response?.data?.detail || err.message
        : 'Takeover failed.')
    } finally {
      setAgentBusy(false)
    }
  }

  async function sendAgentReply() {
    if (!opsSelected || !agentMessage.trim() || agentBusy) return
    setAgentBusy(true)
    try {
      await api.post(
        `/api/conversations/${opsSelected.conversation_id}/human-messages`,
        { text: agentMessage.trim(), agent_name: 'Operations Team' }
      )
      setAgentMessage('')
      await openOperationsConversation({
        conversation_id: opsSelected.conversation_id,
        awb: opsSelected.awb,
        customer_name: 'Customer',
        status: 'human_handover',
        current_state: 'human_handover',
        language: opsSelected.language || 'english'
      })
      await loadOperationsConversations()
    } catch (err) {
      setNotice(axios.isAxiosError(err)
        ? err.response?.data?.detail || err.message
        : 'Unable to send agent reply.')
    } finally {
      setAgentBusy(false)
    }
  }

  async function resumeOperationsAI() {
    if (!opsSelected) return
    setAgentBusy(true)
    try {
      await api.post(
        `/api/conversations/${opsSelected.conversation_id}/resume`
      )
      await openOperationsConversation({
        conversation_id: opsSelected.conversation_id,
        awb: opsSelected.awb,
        customer_name: 'Customer',
        status: 'active',
        current_state: 'active',
        language: opsSelected.language || 'english'
      })
      await loadOperationsConversations()
      setNotice('AI handling resumed.')
    } catch (err) {
      setNotice(axios.isAxiosError(err)
        ? err.response?.data?.detail || err.message
        : 'Unable to resume AI.')
    } finally {
      setAgentBusy(false)
    }
  }

  useEffect(() => {
    if (activeTab === 'conversations' || activeTab === 'human') {
      void loadOperationsConversations()
    }
  }, [activeTab])

  async function loadAnalytics() {
    setAnalyticsLoading(true)
    setAnalyticsError('')
    try {
      const response = await api.get('/api/analytics/overview')
      setAnalytics(response.data)
    } catch (err) {
      setAnalyticsError(
        axios.isAxiosError(err)
          ? err.response?.data?.detail || err.message
          : 'Unable to load analytics.'
      )
    } finally {
      setAnalyticsLoading(false)
    }
  }

  useEffect(() => {
    if (activeTab === 'analytics') {
      void loadAnalytics()
    }
  }, [activeTab])

  const totalPages = Math.max(1, Math.ceil(total / 10))

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark"><Truck size={23} /></div>
          <div>
            <strong>rescueflow<span>.ai</span></strong>
            <small>DELIVERY INTELLIGENCE</small>
          </div>
        </div>

        <div className="nav-label">WORKSPACE</div>
        <nav>
          <button className={`nav-item ${activeTab === 'overview' ? 'active' : ''}`} onClick={() => setActiveTab('overview')}><LayoutDashboard size={18} /> Overview</button>
          <button className={`nav-item ${activeTab === 'ndr' ? 'active' : ''}`} onClick={() => setActiveTab('ndr')}><Package size={18} /> NDR Management <span className="nav-count">{total}</span></button>
          <button className={`nav-item ${activeTab === 'conversations' ? 'active' : ''}`} onClick={() => setActiveTab('conversations')}><MessageSquare size={18} /> Conversations</button>
          <button className={`nav-item ${activeTab === 'human' ? 'active' : ''}`} onClick={() => setActiveTab('human')}><Users size={18} /> Human Review <span className="nav-count">{opsConversations.filter(x => x.status === 'human_handover').length}</span></button>
          <button className={`nav-item ${activeTab === 'analytics' ? 'active' : ''}`} onClick={() => setActiveTab('analytics')}><Activity size={18} /> Analytics</button>
        </nav>

        <div className="sidebar-bottom">
          <div className="system-card">
            <div className="system-title"><span className="live-dot" /> SYSTEM STATUS</div>
            <strong>All systems operational</strong>
            <small>Connected to TMS API</small>
          </div>
          <a className="nav-item"><Settings size={18} /> Settings</a>
          <div className="profile">
            <div className="avatar">RF</div>
            <div><strong>Operations Team</strong><small>Admin workspace</small></div>
          </div>
        </div>
      </aside>

      <main className="main-content">
        <header className="topbar">
          <div className="breadcrumb">Workspace <span>/</span> Overview</div>
          <div className="top-actions">
            <span className="connection"><span className="live-dot" /> TMS Connected</span>
            <button className="icon-button" onClick={() => void loadNdrs(page)}>
              <RefreshCw size={17} />
            </button>
            <div className="avatar small-avatar">RF</div>
          </div>
        </header>

        {(activeTab === 'overview' || activeTab === 'ndr') && <div className="page-content">
          <section className="welcome-row">
            <div>
              <div className="eyebrow">OPERATIONS CENTER</div>
              <h1>Delivery overview</h1>
              <p>Monitor failed deliveries and recover shipments with AI-powered customer engagement.</p>
            </div>
            <button className="refresh-button" onClick={() => void loadNdrs(page)} disabled={loading}>
              <RefreshCw size={15} /> Refresh data
            </button>
          </section>

          {error && <div className="error-banner"><AlertCircle size={17} /> {error}</div>}
          {notice && <div className="notice-banner">{notice}<button onClick={() => setNotice('')}><X size={15}/></button></div>}

          {activeTab === "overview" && <section className="stats-grid">
            <div className="stat-card">
              <div className="stat-top"><span>Open NDR records</span><div className="stat-icon orange"><Package size={19}/></div></div>
              <strong>{total.toLocaleString('en-IN')}</strong>
              <div className="stat-foot"><span className="stat-neutral">TMS reported total</span></div>
            </div>
            <div className="stat-card">
              <div className="stat-top"><span>Records on this page</span><div className="stat-icon blue"><Truck size={19}/></div></div>
              <strong>{records.length}</strong>
              <div className="stat-foot"><span className="stat-neutral">Currently loaded</span></div>
            </div>
            <div className="stat-card">
              <div className="stat-top"><span>COD value on page</span><div className="stat-icon green"><CircleDollarSign size={19}/></div></div>
              <strong>{money(codTotal)}</strong>
              <div className="stat-foot"><span className="stat-neutral">Loaded records only</span></div>
            </div>
            <div className="stat-card">
              <div className="stat-top"><span>AI workspace</span><div className="stat-icon purple"><Bot size={19}/></div></div>
              <strong className="status-text">Ready</strong>
              <div className="stat-foot"><span className="stat-positive"><CheckCircle2 size={13}/> API available</span></div>
            </div>
          </section>}

          {activeTab === "overview" && <section className="overview-grid">
            <div className="panel chart-panel">
              <div className="panel-heading">
                <div><h2>NDR reason distribution</h2><p>Current loaded page · {records.length} records</p></div>
                <span className="chart-tag">LIVE DATA</span>
              </div>
              {reasons.length ? (
                <div className="chart-wrap">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={reasons} layout="vertical" margin={{ left: 8, right: 20 }}>
                      <CartesianGrid strokeDasharray="3 3" horizontal={false} stroke="#edf0f3"/>
                      <XAxis type="number" allowDecimals={false} axisLine={false} tickLine={false}/>
                      <YAxis dataKey="reason" type="category" width={145} axisLine={false} tickLine={false} tick={{fontSize: 11}}/>
                      <Tooltip cursor={{fill:'#f6f8fa'}}/>
                      <Bar dataKey="count" fill="#0d9488" radius={[0,5,5,0]} barSize={19}/>
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              ) : <div className="empty-chart">No NDR data available.</div>}
            </div>

            <div className="panel insight-panel">
              <div className="panel-heading">
                <div><h2>RescueFlow intelligence</h2><p>Operational signals</p></div>
                <div className="ai-icon"><Bot size={19}/></div>
              </div>
              <div className="insight-item">
                <div className="insight-icon orange"><AlertCircle size={17}/></div>
                <div><strong>Delivery exceptions</strong><p>{total.toLocaleString('en-IN')} open NDRs reported by TMS.</p></div>
              </div>
              <div className="insight-item">
                <div className="insight-icon green"><CircleDollarSign size={17}/></div>
                <div><strong>COD exposure</strong><p>{money(codTotal)} across the currently loaded page.</p></div>
              </div>
              <div className="insight-item">
                <div className="insight-icon blue"><ShieldCheck size={17}/></div>
                <div><strong>Confirmation-first actions</strong><p>Customer confirmation is required before AI delivery reattempt writeback.</p></div>
              </div>
              <div className="insight-footer"><span className="live-dot"/> Connected to live TMS read API</div>
            </div>
          </section>}

          {activeTab === "ndr" && <section className="panel ndr-panel">
            <div className="table-heading">
              <div><h2>Delivery exceptions</h2><p>Review failed deliveries and start customer recovery conversations.</p></div>
              <div className="table-actions">
                <div className="search-box"><Search size={16}/><input value={search} onChange={e => setSearch(e.target.value)} placeholder="Search AWB, customer, brand..." /></div>
                <select value={status} onChange={e => setStatus(e.target.value as 'open' | 'closed')}>
                  <option value="open">Open NDRs</option>
                  <option value="closed">Closed NDRs</option>
                </select>
              </div>
            </div>

            <div className="table-scroll">
              <table>
                <thead><tr>
                  <th>SHIPMENT / CUSTOMER</th><th>BRAND</th><th>FAILURE REASON</th>
                  <th>ATTEMPTS</th><th>PAYMENT</th><th>COD VALUE</th><th>ACTION</th>
                </tr></thead>
                <tbody>
                  {loading ? (
                    <tr><td colSpan={7} className="table-empty"><Loader2 className="spin" size={20}/> Loading TMS records...</td></tr>
                  ) : filtered.length === 0 ? (
                    <tr><td colSpan={7} className="table-empty">No matching NDR records found.</td></tr>
                  ) : filtered.map(item => (
                    <tr key={item.ndr_id} className={selected?.ndr_id === item.ndr_id ? 'selected-row' : ''} onClick={() => {setSelected(item); setConversation(null)}}>
                      <td><div className="shipment-cell"><strong>{item.awb}</strong><span>{item.customer.name}</span></div></td>
                      <td><span className="brand-pill">{item.brand}</span></td>
                      <td><span className="reason-pill">{item.reason_code.replaceAll('_', ' ')}</span></td>
                      <td><span className="attempt-pill">{item.attempt_no} attempts</span></td>
                      <td>{item.payment_mode}</td>
                      <td className="money-cell">{money(item.cod_amount)}</td>
                      <td><button className="view-button" onClick={e => {e.stopPropagation(); setSelected(item); setConversation(null)}}>View <ChevronRight size={14}/></button></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="pagination">
              <span>Showing page {page} of {totalPages} · {total.toLocaleString('en-IN')} records</span>
              <div>
                <button disabled={page <= 1 || loading} onClick={() => void loadNdrs(page - 1)}><ChevronLeft size={16}/> Previous</button>
                <button disabled={page >= totalPages || loading} onClick={() => void loadNdrs(page + 1)}>Next <ChevronRight size={16}/></button>
              </div>
            </div>
          </section>}
        </div>}

        {activeTab === 'analytics' && (
          <div className="page-content">
            <section className="welcome-row">
              <div>
                <div className="eyebrow">PERFORMANCE INSIGHTS</div>
                <h1>Analytics dashboard</h1>
                <p>Monitor customer engagement, recovery interventions and delivery exceptions.</p>
              </div>
              <button className="refresh-button" onClick={() => void loadAnalytics()} disabled={analyticsLoading}>
                <RefreshCw size={15}/> {analyticsLoading ? 'Refreshing...' : 'Refresh analytics'}
              </button>
            </section>

            {analyticsError && <div className="error-banner"><AlertCircle size={17}/>{analyticsError}</div>}
            {analyticsLoading && !analytics && <div className="panel">Loading analytics...</div>}

            {analytics && (
              <>
                <section className="stats-grid">
                  <div className="stat-card">
                    <div className="stat-top">Local shipments</div>
                    <strong>{analytics.local.total_shipments.toLocaleString('en-IN')}</strong>
                    <div className="stat-foot">Tracked in RescueFlow</div>
                  </div>
                  <div className="stat-card">
                    <div className="stat-top">Customers contacted</div>
                    <strong>{analytics.local.customers_contacted.toLocaleString('en-IN')}</strong>
                    <div className="stat-foot">Local customer records</div>
                  </div>
                  <div className="stat-card">
                    <div className="stat-top">Conversations</div>
                    <strong>{analytics.local.total_conversations.toLocaleString('en-IN')}</strong>
                    <div className="stat-foot">Total conversations created</div>
                  </div>
                  <div className="stat-card">
                    <div className="stat-top">Successful interventions</div>
                    <strong>{analytics.local.successful_interventions.toLocaleString('en-IN')}</strong>
                    <div className="stat-foot">Successful write-backs, not confirmed deliveries</div>
                  </div>
                </section>

                <section className="stats-grid">
                  <div className="stat-card">
                    <div className="stat-top">Live open NDRs</div>
                    <strong>{analytics.live_tms.open_ndrs?.toLocaleString('en-IN') ?? '—'}</strong>
                    <div className="stat-foot">TMS reported total</div>
                  </div>
                  <div className="stat-card">
                    <div className="stat-top">Live closed NDRs</div>
                    <strong>{analytics.live_tms.closed_ndrs?.toLocaleString('en-IN') ?? '—'}</strong>
                    <div className="stat-foot">TMS reported total</div>
                  </div>
                  <div className="stat-card">
                    <div className="stat-top">Human handovers</div>
                    <strong>{analytics.local.human_handovers.toLocaleString('en-IN')}</strong>
                    <div className="stat-foot">Escalated conversations</div>
                  </div>
                  <div className="stat-card">
                    <div className="stat-top">Total interventions</div>
                    <strong>{analytics.local.total_actions.toLocaleString('en-IN')}</strong>
                    <div className="stat-foot">All recorded action attempts</div>
                  </div>
                </section>

                <section className="overview-grid">
                  <div className="panel chart-panel">
                    <div className="panel-heading">
                      <div><h2>Intervention status</h2><p>Local TMS write-back outcomes</p></div>
                      <span className="chart-tag">LOCAL DATA</span>
                    </div>
                    <div className="chart-wrap">
                      <ResponsiveContainer width="100%" height="100%">
                        <BarChart
                          data={Object.entries(analytics.local.action_statuses || {}).map(([name, count]) => ({name: name.replaceAll('_', ' '), count: Number(count)}))}
                          layout="vertical"
                          margin={{left: 8, right: 20}}
                        >
                          <CartesianGrid strokeDasharray="3 3" horizontal={false} stroke="#edf0f3"/>
                          <XAxis type="number" allowDecimals={false} axisLine={false} tickLine={false}/>
                          <YAxis dataKey="name" type="category" width={125} axisLine={false} tickLine={false} tick={{fontSize: 10}}/>
                          <Tooltip/>
                          <Bar dataKey="count" fill="#0d9488" radius={[0,5,5,0]} barSize={19}/>
                        </BarChart>
                      </ResponsiveContainer>
                    </div>
                  </div>

                  <div className="panel chart-panel">
                    <div className="panel-heading">
                      <div><h2>Conversation status</h2><p>Current local conversation states</p></div>
                      <span className="chart-tag">LOCAL DATA</span>
                    </div>
                    <div className="chart-wrap">
                      <ResponsiveContainer width="100%" height="100%">
                        <BarChart
                          data={Object.entries(analytics.local.conversation_statuses || {}).map(([name, count]) => ({name: name.replaceAll('_', ' '), count: Number(count)}))}
                          layout="vertical"
                          margin={{left: 8, right: 20}}
                        >
                          <CartesianGrid strokeDasharray="3 3" horizontal={false} stroke="#edf0f3"/>
                          <XAxis type="number" allowDecimals={false} axisLine={false} tickLine={false}/>
                          <YAxis dataKey="name" type="category" width={125} axisLine={false} tickLine={false} tick={{fontSize: 10}}/>
                          <Tooltip/>
                          <Bar dataKey="count" fill="#4c83d2" radius={[0,5,5,0]} barSize={19}/>
                        </BarChart>
                      </ResponsiveContainer>
                    </div>
                  </div>
                </section>

                <section className="overview-grid">
                  <div className="panel">
                    <div className="panel-heading">
                      <div><h2>Intervention types</h2><p>Recorded action distribution</p></div>
                    </div>
                    <div className="analytics-breakdown">
                      {Object.entries(analytics.local.action_types || {}).map(([name, count]) => (
                        <div className="analytics-breakdown-row" key={name}>
                          <span>{name.replaceAll('_', ' ')}</span>
                          <strong>{Number(count).toLocaleString('en-IN')}</strong>
                        </div>
                      ))}
                    </div>
                  </div>
                  <div className="panel">
                    <div className="panel-heading">
                      <div><h2>Rescue measurement</h2><p>Metrics requiring delivery confirmation</p></div>
                    </div>
                    <div className="analytics-breakdown">
                      <div className="analytics-breakdown-row"><span>Confirmed rescues</span><strong>Not tracked</strong></div>
                      <div className="analytics-breakdown-row"><span>Average resolution time</span><strong>Not tracked</strong></div>
                    </div>
                    <p className="analytics-note">{analytics.local.resolution_metrics_note}</p>
                  </div>
                </section>

                <div className="panel analytics-source-note">
                  <strong>{analytics.live_tms.available ? 'TMS analytics connected' : 'TMS analytics unavailable'}</strong>
                  <p>
                    TMS reports {analytics.live_tms.total_ndr_records?.toLocaleString('en-IN') ?? '—'} total NDR records.
                    Sampled records: {analytics.live_tms.sampled_records ?? 0}.
                    Unique AWBs in sample: {analytics.live_tms.sampled_unique_awbs ?? 0}.
                  </p>
                  {analytics.live_tms.error_type && <p>Connection error: {analytics.live_tms.error_type}</p>}
                </div>
              </>
            )}
          </div>
        )}

        {(activeTab === 'conversations' || activeTab === 'human') && (
          <div className="page-content">
            <section className="welcome-row">
              <div>
                <div className="eyebrow">OPERATIONS CENTER</div>
                <h1>{activeTab === 'human' ? 'Human Review Queue' : 'Customer Conversations'}</h1>
                <p>Monitor conversations and coordinate customer recovery.</p>
              </div>
              <button className="refresh-button" onClick={() => void loadOperationsConversations()} disabled={opsLoading}>
                <RefreshCw size={15}/> Refresh
              </button>
            </section>

            <section className="stats-grid">
              <div className="stat-card"><div className="stat-top">Total conversations</div><strong>{opsConversations.length}</strong></div>
              <div className="stat-card"><div className="stat-top">Human review</div><strong>{opsConversations.filter(x => x.status === 'human_handover').length}</strong></div>
              <div className="stat-card"><div className="stat-top">AI active</div><strong>{opsConversations.filter(x => x.status === 'active').length}</strong></div>
              <div className="stat-card"><div className="stat-top">Other statuses</div><strong>{opsConversations.filter(x => !['active', 'human_handover'].includes(x.status)).length}</strong></div>
            </section>

            <section className="panel ndr-panel">
              <div className="table-heading">
                <div><h2>{activeTab === 'human' ? 'Awaiting human support' : 'All conversations'}</h2><p>Select a conversation to inspect its history and take action.</p></div>
              </div>
              <div className="table-scroll">
                <table>
                  <thead><tr><th>AWB</th><th>CUSTOMER</th><th>STATUS</th><th>ASSIGNED TO</th><th>LATEST MESSAGE</th><th>ACTION</th></tr></thead>
                  <tbody>
                    {opsLoading ? (
                      <tr><td colSpan={6} className="table-empty">Loading conversations...</td></tr>
                    ) : opsConversations.filter(x => activeTab !== 'human' || x.status === 'human_handover').length === 0 ? (
                      <tr><td colSpan={6} className="table-empty">No conversations found.</td></tr>
                    ) : opsConversations.filter(x => activeTab !== 'human' || x.status === 'human_handover').map(item => (
                      <tr key={item.conversation_id} className="conversation-click-row" onClick={() => void openOperationsConversation(item)} title="Open conversation and shipment timeline">
                        <td><strong>{item.awb}</strong></td>
                        <td>{item.customer_name || 'Customer'}</td>
                        <td><span className={item.status === 'human_handover' ? 'handover-badge' : 'active-badge'}>{item.status}</span></td>
                        <td>{item.assigned_to || '—'}</td>
                        <td>{item.latest_message || '—'}</td>
                        <td><button className="view-button" onClick={() => void openOperationsConversation(item)}>Open <ChevronRight size={14}/></button></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>

            {opsSelected && (
              <section ref={opsDetailRef} className="panel" style={{marginTop: 18}}>
                <div className="panel-heading">
                  <div><h2>Conversation #{opsSelected.conversation_id} · {opsSelected.awb}</h2><p>{opsSelected.status} · {opsSelected.current_state}</p></div>
                  <button className="icon-button" onClick={() => setOpsSelected(null)}><X size={16}/></button>
                </div>
                <div className="chat-messages" style={{maxHeight: 360}}>
                  {(opsSelected.messages || []).map((msg, i) => (
                    <div key={msg.id ?? i} className={`chat-bubble ${msg.role === 'customer' ? 'customer-bubble' : 'assistant-bubble'}`}>
                      <small>{msg.role === 'customer' ? 'Customer' : msg.role === 'agent' ? 'Operations Team' : 'RescueFlow AI'}</small>
                      {msg.content}
                    </div>
                  ))}
                </div>

                <div className="shipment-timeline" style={{marginTop: 22}}>
                  <div className="panel-heading">
                    <div>
                      <h2>Shipment Timeline</h2>
                      <p>Shipment, conversation and delivery action history</p>
                    </div>
                    <button
                      className="refresh-button"
                      onClick={() => {
                        const item = opsConversations.find(
                          x => x.conversation_id === opsSelected.conversation_id
                        )
                        if (item) void openOperationsConversation(item)
                      }}
                      disabled={timelineLoading}
                    >
                      <RefreshCw size={14}/> Refresh
                    </button>
                  </div>

                  {timelineLoading ? (
                    <p className="chat-empty">Loading shipment timeline...</p>
                  ) : timelineEvents.length === 0 ? (
                    <p className="chat-empty">No timeline events available.</p>
                  ) : (
                    <div className="timeline-list">
                      {timelineEvents.map(event => (
                        <div className="timeline-item" key={event.id}>
                          <div className={`timeline-dot timeline-${event.status.toLowerCase()}`} />
                          <div className="timeline-content">
                            <div className="timeline-event-heading">
                              <strong>{event.title}</strong>
                              <span className={`timeline-status status-${event.status.toLowerCase()}`}>
                                {event.status.replaceAll('_', ' ')}
                              </span>
                            </div>
                            <p>{event.description}</p>
                            <small>
                              {event.created_at
                                ? new Date(event.created_at).toLocaleString()
                                : 'Time unavailable'}
                            </small>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>

                {opsSelected.status !== 'human_handover' ? (
                  <button className="primary-button" onClick={() => void takeoverOperationsConversation()} disabled={agentBusy}> <Users size={15}/> Take over conversation</button>
                ) : (
                  <>
                    <div className="handover-note"><LifeBuoy size={16}/> {opsSelected.handover_reason || 'Assigned to human support.'}</div>
                    <form className="chat-compose" onSubmit={e => {e.preventDefault(); void sendAgentReply()}}>
                      <input value={agentMessage} onChange={e => setAgentMessage(e.target.value)} placeholder="Write a reply as Operations Team..." />
                      <button disabled={agentBusy || !agentMessage.trim()}><Send size={16}/></button>
                    </form>
                    <button className="refresh-button" style={{marginTop: 12}} onClick={() => void resumeOperationsAI()} disabled={agentBusy}>Resume AI handling</button>
                  </>
                )}
              </section>
            )}
          </div>
        )}

      </main>

      {selected && (
        <div className="drawer-backdrop" onClick={() => {setSelected(null); setConversation(null)}}>
          <aside className="detail-drawer" onClick={e => e.stopPropagation()}>
            <div className="drawer-header">
              <div><div className="eyebrow">SHIPMENT DETAILS</div><h2>{selected.awb}</h2></div>
              <button className="icon-button" onClick={() => {setSelected(null); setConversation(null)}}><X size={18}/></button>
            </div>
            <div className="drawer-body">
              <div className="customer-card">
                <div className="avatar customer-avatar">{selected.customer.name.split(' ').map(x => x[0]).slice(0,2).join('')}</div>
                <div><strong>{selected.customer.name}</strong><span>{selected.customer.phone}</span></div>
              </div>
              <div className="detail-section"><h3>Delivery information</h3>
                <div className="detail-line"><span>Brand</span><strong>{selected.brand}</strong></div>
                <div className="detail-line"><span>Failure reason</span><strong>{selected.reason_code.replaceAll('_',' ')}</strong></div>
                <div className="detail-line"><span>Courier remark</span><strong>{selected.courier_remark || '—'}</strong></div>
                <div className="detail-line"><span>Attempt number</span><strong>{selected.attempt_no}</strong></div>
                <div className="detail-line"><span>Payment mode</span><strong>{selected.payment_mode}</strong></div>
                <div className="detail-line"><span>COD amount</span><strong>{money(selected.cod_amount)}</strong></div>
                <div className="detail-line"><span>City / PIN</span><strong>{selected.address.city} · {selected.address.pincode}</strong></div>
                <div className="detail-line"><span>Address</span><strong>{selected.address.line1}</strong></div>
                <div className="detail-line"><span>Item</span><strong>{selected.items?.map(x => `${x.name} × ${x.qty}`).join(', ') || '—'}</strong></div>
              </div>
              <div className="conversation-start">
                <div className="conversation-title"><Bot size={18}/><strong>AI customer recovery</strong></div>
                <p>Start a customer conversation to understand the delivery issue and guide the customer through a recovery option.</p>
                <button className="primary-button full-button" onClick={() => void startConversation(selected)} disabled={creating}>
                  {creating ? <Loader2 className="spin" size={16}/> : <MessageSquare size={16}/>}
                  {creating ? 'Starting conversation...' : 'Start AI conversation'}
                </button>
              </div>

              {conversation && (
                <div className="chat-panel">
                  <div className="chat-heading"><div><strong>AI conversation #{conversation.conversation_id}</strong><small>{conversation.status} · {conversation.current_state}</small></div>
                    <span className={conversation.status === 'human_handover' ? 'handover-badge' : 'active-badge'}>{conversation.status === 'human_handover' ? 'Human review' : conversation.status}</span>
                  </div>
                  <div className="chat-messages">
                    {(conversation.messages || []).map((msg, index) => (
                      <div key={msg.id ?? index} className={`chat-bubble ${msg.role === 'customer' ? 'customer-bubble' : 'assistant-bubble'}`}>
                        <small>{msg.role === 'customer' ? 'Customer' : 'RescueFlow AI'}</small>
                        {msg.content}
                      </div>
                    ))}
                    {!conversation.messages?.length && <p className="chat-empty">Conversation created. Send a message to begin.</p>}
                  </div>
                  {conversation.status === 'active' && (
                    <form className="chat-compose" onSubmit={e => {e.preventDefault(); void sendMessage()}}>
                      <input value={message} onChange={e => setMessage(e.target.value)} placeholder="Type a customer message..." />
                      <button disabled={sending || !message.trim()}><Send size={16}/></button>
                    </form>
                  )}
                  {conversation.status === 'human_handover' && <div className="handover-note"><LifeBuoy size={16}/> Human support required. {conversation.handover_reason || ''}</div>}
                </div>
              )}
            </div>
          </aside>
        </div>
      )}
    </div>
  )
}

export default App
