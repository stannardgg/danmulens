import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { Layout } from './components/Layout'
import { LlmProvider } from './hooks/useLlmContext'
import { Filters } from './pages/Filters'
import { Library } from './pages/Library'
import { Settings } from './pages/Settings'
import { TaskDetail } from './pages/TaskDetail'
import { Workbench } from './pages/Workbench'

export function App() {
  return (
    <BrowserRouter>
      <LlmProvider>
        <Layout>
          <Routes>
            <Route path="/" element={<Workbench />} />
            <Route path="/tasks/:id" element={<TaskDetail />} />
            <Route path="/library" element={<Library />} />
            <Route path="/filters" element={<Filters />} />
            <Route path="/settings" element={<Settings />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </Layout>
      </LlmProvider>
    </BrowserRouter>
  )
}

export default App
