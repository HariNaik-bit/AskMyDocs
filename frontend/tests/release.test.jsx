import { afterEach, expect, test, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { ReleaseGate, Declarations, declarationsPayload } from '../src/ReleaseAccess'
import { AuthForm } from '../src/pages/Account'
import { authRequest } from '../src/services/api'

vi.mock('../src/services/api', () => ({ authRequest: vi.fn(), request: vi.fn(), login: vi.fn(), logout: vi.fn(), changePassword: vi.fn() }))
afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.clearAllMocks() })

test('release policy failure blocks the app', async () => {
  vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('offline')))
  render(<ReleaseGate><div>Private app</div></ReleaseGate>)
  expect(await screen.findByRole('alert')).toBeTruthy()
  expect(screen.queryByText('Private app')).toBeNull()
})
test('preview renders without changing its signup form', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok:true,json:async()=>({restricted:false}) }))
  render(<ReleaseGate><AuthForm register navigate={()=>{}} /></ReleaseGate>)
  expect(await screen.findByText('Create an account')).toBeTruthy()
  expect(screen.queryByLabelText('Invitation')).toBeNull()
})
test('production displays privacy and requires invitation plus all consent declarations', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ok:true,json:async()=>({restricted:true})}))
  authRequest.mockResolvedValue({})
  render(<ReleaseGate><AuthForm register navigate={()=>{}} /></ReleaseGate>)
  const invitation=await screen.findByLabelText('Invitation')
  expect(invitation.required).toBe(true)
  expect(screen.getByText(/human reviewers/)).toBeTruthy()
  const boxes=screen.getAllByRole('checkbox')
  expect(boxes).toHaveLength(4)
  for(const box of boxes) { expect(box.required).toBe(true);fireEvent.click(box) }
  fireEvent.change(invitation,{target:{value:'synthetic'.repeat(8)}})
  fireEvent.change(screen.getByLabelText('Full name'),{target:{value:'Sample Adult'}})
  fireEvent.change(screen.getByLabelText('Email address'),{target:{value:'adult@example.com'}})
  fireEvent.change(screen.getByLabelText('Password',{exact:true}),{target:{value:'SyntheticPassword123'}})
  fireEvent.change(screen.getByLabelText('Confirm password'),{target:{value:'SyntheticPassword123'}})
  fireEvent.submit(screen.getByRole('button',{name:'Create account'}).closest('form'))
  expect(authRequest).toHaveBeenCalledWith('register',expect.objectContaining({
    adult:true,india:true,non_sensitive:true,consent:true,invitation:'synthetic'.repeat(8),
  }))
})
test('unchecked declarations are explicit false values', () => {
  render(<form><Declarations /></form>)
  const data=declarationsPayload(screen.getByLabelText('Invitation').closest('form'))
  expect(data.adult).toBe(false)
  expect(data.consent).toBe(false)
})
