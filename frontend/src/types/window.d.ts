export {}
declare global {
  interface Window {
    flushStudioForClose?: () => Promise<boolean>
    chrome?: { webview?: { postMessage: (value: unknown) => void } }
  }
}
