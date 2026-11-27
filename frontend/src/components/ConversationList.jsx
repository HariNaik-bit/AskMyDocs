import { MessageSquare, Pencil, Plus, Trash2 } from 'lucide-react'
import { useState } from 'react'

export default function ConversationList({ conversations, selected, disabled, open, create, rename, remove }) {
  const [editing, setEditing] = useState(null)
  const [title, setTitle] = useState('')
  return <section className="panel conversation-list" aria-label="Conversation history">
    <div className="panel-title"><MessageSquare size={18} /><h2>Conversations</h2>
      <button type="button" className="icon-button push-right" aria-label="New chat" title="New chat" disabled={disabled} onClick={create}><Plus size={19} /></button>
    </div>
    {conversations.length === 0 && <p className="muted sidebar-empty">Your saved chats will appear here.</p>}
    <ul>
      {conversations.map(item => <li key={item.id} className={selected === item.id ? 'selected' : ''}>
        {editing === item.id ? <form onSubmit={event => { event.preventDefault(); rename(item.id, title.trim()); setEditing(null) }}>
          <input aria-label="Conversation title" value={title} onChange={event => setTitle(event.target.value)} required maxLength={120} />
          <button className="button secondary" type="submit" disabled={!title.trim()}>Save</button>
          <button className="button text-button" type="button" onClick={() => setEditing(null)}>Cancel</button>
        </form> : <>
          <button type="button" className="conversation-title" title={item.title} disabled={disabled} onClick={() => open(item.id)}>{item.title}</button>
          <button type="button" className="icon-button" aria-label={`Rename ${item.title}`} disabled={disabled}
            onClick={() => { setEditing(item.id); setTitle(item.title) }}><Pencil size={15} /></button>
          <button type="button" className="icon-button delete" aria-label={`Delete ${item.title}`} disabled={disabled} onClick={() => remove(item.id)}><Trash2 size={15} /></button>
        </>}
      </li>)}
    </ul>
  </section>
}
