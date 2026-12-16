import { app, shell, BrowserWindow, dialog, ipcMain } from 'electron'
import { spawn } from 'child_process'
import { join } from 'path'
import { electronApp, optimizer, is } from '@electron-toolkit/utils'
import icon from '../../resources/icon.png?asset'

const backendUrl = 'http://127.0.0.1:8000'

// Starts the FastAPI backend (../backend) with uv and resolves once /health answers.
// Loading the embedding model takes a few seconds, so requests wait on this.
function startBackend(): Promise<void> {
  const backend = spawn(
    'uv',
    // -X utf8: ModernBookNLP opens its input files without an encoding.
    ['run', 'python', '-X', 'utf8', '-m', 'uvicorn', 'main:app', '--port', '8000'],
    {
      cwd: join(app.getAppPath(), '..', 'backend'),
      stdio: 'inherit'
    }
  )
  app.on('will-quit', () => backend.kill())

  return new Promise((resolve) => {
    const poll = (): void => {
      fetch(backendUrl + '/health')
        .then(() => resolve())
        .catch(() => setTimeout(poll, 500))
    }
    poll()
  })
}

// GET when there is no body or method, POST JSON when body is given, or custom method (e.g. DELETE).
async function backendRequest(
  backendReady: Promise<void>,
  path: string,
  body?: object,
  method?: string
): Promise<unknown> {
  await backendReady
  const options: RequestInit | undefined = body
    ? {
        method: method ?? 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body)
      }
    : method
      ? { method }
      : undefined
  const response = await fetch(backendUrl + path, options)
  if (!response.ok) throw new Error(await response.text())
  return response.json()
}

function registerSourceHandlers(backendReady: Promise<void>): void {
  ipcMain.handle('backend:health', () => backendRequest(backendReady, '/health'))
  ipcMain.handle('sources:list', () => backendRequest(backendReady, '/sources'))
  ipcMain.handle('sources:delete', (_, sourceId: string) =>
    backendRequest(backendReady, '/sources?source_id=' + encodeURIComponent(sourceId), undefined, 'DELETE')
  )
  ipcMain.handle('sources:characters', (_, sourceId: string) =>
    backendRequest(backendReady, '/characters?source_id=' + encodeURIComponent(sourceId))
  )
  ipcMain.handle('sources:add-webpage', (_, url: string) =>
    backendRequest(backendReady, '/sources/webpage', { url })
  )
  ipcMain.handle('sources:add-epub', async () => {
    const result = await dialog.showOpenDialog({
      title: 'Add Ebook',
      filters: [{ name: 'EPUB', extensions: ['epub'] }],
      properties: ['openFile']
    })
    if (result.canceled) return null
    return backendRequest(backendReady, '/sources/epub', { path: result.filePaths[0] })
  })
  ipcMain.handle('sources:add-text', async () => {
    const result = await dialog.showOpenDialog({
      title: 'Add Text File',
      filters: [{ name: 'Text and Markdown', extensions: ['txt', 'md', 'markdown'] }],
      properties: ['openFile']
    })
    if (result.canceled) return null
    return backendRequest(backendReady, '/sources/text', { path: result.filePaths[0] })
  })
  ipcMain.handle('dialogue:attribute', (_, paragraphs: string[]) =>
    backendRequest(backendReady, '/dialogue/attribute', { paragraphs })
  )
  ipcMain.handle('facts:check', (_, paragraphs: string[]) =>
    backendRequest(backendReady, '/facts/check', { paragraphs })
  )
  ipcMain.handle('checks:all', (_, paragraphs: string[]) =>
    backendRequest(backendReady, '/check/all', { paragraphs })
  )
}

function createWindow(): void {
  // Create the browser window.
  const mainWindow = new BrowserWindow({
    width: 1350,
    height: 820,
    show: false,
    autoHideMenuBar: true,
    // Hide Windows' title bar; our own TitleBar component draws it instead.
    // titleBarOverlay keeps the real minimize/maximize/close buttons.
    // color / symbolColor match --bg-titlebar / --text in assets/themes.css.
    // height 40 = title bar height minus its 2px accent line.
    titleBarStyle: 'hidden',
    titleBarOverlay: { color: '#010409', symbolColor: '#c9d1d9', height: 40 },
    ...(process.platform === 'linux' ? { icon } : {}),
    webPreferences: {
      preload: join(__dirname, '../preload/index.js'),
      sandbox: false
    }
  })

  mainWindow.on('ready-to-show', () => {
    mainWindow.show()
  })

  mainWindow.webContents.setWindowOpenHandler((details) => {
    shell.openExternal(details.url)
    return { action: 'deny' }
  })

  // HMR for renderer base on electron-vite cli.
  // Load the remote URL for development or the local html file for production.
  if (is.dev && process.env['ELECTRON_RENDERER_URL']) {
    mainWindow.loadURL(process.env['ELECTRON_RENDERER_URL'])
  } else {
    mainWindow.loadFile(join(__dirname, '../renderer/index.html'))
  }
}

// This method will be called when Electron has finished
// initialization and is ready to create browser windows.
// Some APIs can only be used after this event occurs.
app.whenReady().then(() => {
  // Set app user model id for windows
  electronApp.setAppUserModelId('com.electron')

  // Default open or close DevTools by F12 in development
  // and ignore CommandOrControl + R in production.
  // see https://github.com/alex8088/electron-toolkit/tree/master/packages/utils
  app.on('browser-window-created', (_, window) => {
    optimizer.watchWindowShortcuts(window)
  })

  registerSourceHandlers(startBackend())
  createWindow()

  app.on('activate', function () {
    // On macOS it's common to re-create a window in the app when the
    // dock icon is clicked and there are no other windows open.
    if (BrowserWindow.getAllWindows().length === 0) createWindow()
  })
})

// Quit when all windows are closed, except on macOS. There, it's common
// for applications and their menu bar to stay active until the user quits
// explicitly with Cmd + Q.
app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') {
    app.quit()
  }
})

// In this file you can include the rest of your app's specific main process
// code. You can also put them in separate files and require them here.
