import { mount } from 'svelte'
import './tokens.css'
import './base.css'
import App from './App.svelte'
import { takeToken } from './lib/api'

takeToken()

export default mount(App, { target: document.getElementById('app')! })
