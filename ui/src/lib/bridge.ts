// The plugin around the page (the VST3's web view binds these functions on
// window, each answering with a promise). In a browser there is none: the
// page then works as the plain app.

declare global {
  interface Window {
    dcmPluginGetProject?: () => Promise<string>
    dcmPluginSetProject?: (path: string) => Promise<unknown>
    dcmPluginChooseFolder?: () => Promise<string>
    dcmPluginStartEngine?: () => Promise<boolean>
  }
}

export const bridge = {
  /** The page runs inside the plugin. */
  get present(): boolean {
    return typeof window.dcmPluginGetProject === 'function'
  },

  /** The project folder the plugin remembers (saved in the Live set): the
   * page's ?project= first, else the plugin's. */
  async project(): Promise<string> {
    const asked = new URLSearchParams(location.search).get('project') || ''
    if (asked || !window.dcmPluginGetProject) return asked
    try {
      return (await window.dcmPluginGetProject()) || ''
    } catch {
      return ''
    }
  },

  /** Tells the plugin its project, for Live to save with the set. */
  async setProject(path: string): Promise<void> {
    if (window.dcmPluginSetProject) await window.dcmPluginSetProject(path)
  },

  /** A folder picked in the system's dialog ("" when cancelled, or no
   * plugin to ask). */
  async chooseFolder(): Promise<string> {
    if (!window.dcmPluginChooseFolder) return ''
    try {
      return (await window.dcmPluginChooseFolder()) || ''
    } catch {
      return ''
    }
  },

  /** Asks the plugin to start its engine again (it stops after being idle).
   * False with no plugin, or when it couldn't. */
  async startEngine(): Promise<boolean> {
    if (!window.dcmPluginStartEngine) return false
    try {
      return !!(await window.dcmPluginStartEngine())
    } catch {
      return false
    }
  },
}
