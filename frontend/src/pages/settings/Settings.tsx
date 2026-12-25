import { NavLink, useParams } from 'react-router-dom'
import { useApi } from '../../lib/api'
import { PageHeader } from '../../components/ui'
import StorageCard from '../../components/settings/StorageCard'
import WorkersCard from '../../components/settings/WorkersCard'
import StarrCard from '../../components/settings/StarrCard'
import UsersAdmin from '../../components/settings/UsersAdmin'
import AgentCard from '../../components/settings/AgentCard'
import NetworkHospitalsCard from '../../components/settings/NetworkHospitalsCard'
import { Connections } from './Connections'
import { Profiles } from './Profiles'
import { Usage } from './Usage'

export default function Settings() {
  const { tab = 'starr' } = useParams()
  const { data: conns, reload: reloadConns } = useApi<any>('/api/ai/connections')
  const tabs = [['starr', 'Starr core integration'], ['network', 'Network hospitals'], ['connections', 'AI connections'], ['profiles', 'Profiles & routing'], ['agent', 'AI agent'], ['usage', 'Usage'], ['storage', 'Storage'], ['jobs', 'Jobs'], ['users', 'Users']]

  return (
    <div className="px-5 lg:px-8 py-6 lg:py-8 max-w-[1560px] mx-auto">
      <PageHeader eyebrow="Admin" title="Settings" className="mb-2"
        sub={<>The Starr core integration, AI providers, storage, background jobs, and users and access. A <em>connection</em> is where a model provider lives and how to authenticate; a <em>profile</em> decides which connection and model handle each task.
            Keys are encrypted at rest, never shown again, and every change is written to the audit log.</>} />
      <div className="flex gap-6 border-b hair mt-6">
        {tabs.map(([k, l]) => (
          <NavLink key={k} to={`/settings/${k}`} className={`pb-2 -mb-px border-b-2 text-[13px] ${tab === k ? 'border-ledger text-ledger font-medium' : 'border-transparent text-ink-3 hover:text-ink'}`}>{l}</NavLink>
        ))}
      </div>
      <div className="pt-6">
        {tab === 'users' && <UsersAdmin />}
        {tab === 'connections' && conns && <Connections data={conns} reload={reloadConns} />}
        {tab === 'profiles' && conns && <Profiles conns={conns} />}
        {tab === 'usage' && <Usage />}
        {tab === 'storage' && <StorageCard />}
        {tab === 'starr' && <StarrCard />}
        {tab === 'jobs' && <WorkersCard />}
        {tab === 'agent' && <AgentCard />}
        {tab === 'network' && <NetworkHospitalsCard />}
      </div>
    </div>
  )
}
