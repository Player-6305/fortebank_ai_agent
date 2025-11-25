import React, { useState, useRef, useEffect } from 'react';
import { Send, Bot, User, Loader2, FileText, ShieldAlert } from 'lucide-react';
import ReactMarkdown from 'react-markdown';
import RequirementsPanel from './RequirementsPanel';

const BACKEND_URL = import.meta.env.VITE_BACKEND_URL || 'http://localhost:8000';
const DEMO_MODE = import.meta.env.VITE_DEMO_MODE === 'true';

const ChatInterface = () => {
    const [messages, setMessages] = useState([
        {
            id: 1,
            type: 'agent',
            content: 'Здравствуйте! Я ваш AI бизнес-аналитик ForteBank. Я помогу вам:\n\n- **Диагностировать** бизнес-ситуации\n- **Собрать требования** для проектов\n- **Оптимизировать процессы**\n- **Создать документацию** (Use Cases, User Stories, диаграммы)\n\nКак я могу помочь вам сегодня?'
        }
    ]);
    const [inputValue, setInputValue] = useState('');
    const [selectedFile, setSelectedFile] = useState(null);
    const [isLoading, setIsLoading] = useState(false);
    const [sessionId, setSessionId] = useState(null);
    const [showRequirementsPanel, setShowRequirementsPanel] = useState(false);
    const [health, setHealth] = useState({ status: 'unknown', latency: null });
    const [errorBanner, setErrorBanner] = useState('');
    const [kpi, setKpi] = useState(null);
    const messagesEndRef = useRef(null);
    const fileInputRef = useRef(null);
    const suggestedPrompts = [
        'Собери требования для автоматизации проверки кредитных заявок',
        'Проанализируй, как сократить SLA обработки заявок до 2 дней',
        'Какие KPI задать для процесса дистанционной идентификации?',
        'Нужен список интеграций для запуска нового мобильного продукта'
    ];

    const scrollToBottom = () => {
        messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
    };

    useEffect(() => {
        scrollToBottom();
    }, [messages]);

    useEffect(() => {
        const fetchHealth = async () => {
            try {
                const [healthResp, metricsResp] = await Promise.all([
                    fetch(`${BACKEND_URL}/health`),
                    fetch(`${BACKEND_URL}/metrics`)
                ]);
                if (!healthResp.ok) throw new Error('health-check failed');
                const data = await healthResp.json();
                const metricsData = metricsResp.ok ? await metricsResp.json() : null;
                setHealth({
                    status: data.status || 'healthy',
                    latency: data.avg_chat_latency_ms || null
                });
                if (metricsData) setKpi(metricsData);
                setErrorBanner('');
            } catch (err) {
                setHealth({ status: 'degraded', latency: null });
                setErrorBanner('Нет связи с backend. Проверьте, что сервер запущен.');
            }
        };
        if (DEMO_MODE) {
            setHealth({ status: 'healthy', latency: 120 });
            setKpi({
                chat_calls: 12,
                requirements_p50_ms: 3500,
                artifact_p50_ms: 1200,
                csat_avg: 4.7,
                csat_count: 8,
                demo_mode: true
            });
            return;
        }
        fetchHealth();
        const interval = setInterval(fetchHealth, 20000);
        return () => clearInterval(interval);
    }, []);

    const handleFileChange = (e) => {
        if (e.target.files && e.target.files[0]) {
            setSelectedFile(e.target.files[0]);
        }
    };

    const handleSendMessage = async (e) => {
        e.preventDefault();
        if (!inputValue.trim() && !selectedFile) return;

        const userMessage = {
            id: Date.now(),
            type: 'user',
            content: inputValue,
            fileName: selectedFile ? selectedFile.name : null
        };

        setMessages(prev => [...prev, userMessage]);
        setInputValue('');
        setSelectedFile(null);
        setIsLoading(true);
        setErrorBanner('');

        try {
            const formData = new FormData();
            formData.append('message', userMessage.content);
            if (selectedFile) {
                formData.append('file', selectedFile);
            }
            if (sessionId) {
                formData.append('session_id', sessionId);
            }

            const response = await fetch(`${BACKEND_URL}/chat`, {
                method: 'POST',
                body: formData,
            });

            if (!response.ok) {
                throw new Error('Network response was not ok');
            }

            const data = await response.json();

            // Сохраняем session_id
            if (data.session_id && !sessionId) {
                setSessionId(data.session_id);
            }

            const agentMessage = {
                id: Date.now() + 1,
                type: 'agent',
                content: data.response,
                image: data.image
            };

            setMessages(prev => [...prev, agentMessage]);
        } catch (error) {
            console.error('Error:', error);
            setErrorBanner('Ошибка сети или аналитического движка. Попробуйте снова.');
            const errorMessage = {
                id: Date.now() + 1,
                type: 'agent',
                content: "Извините, возникла проблема с подключением к аналитическому движку. Пожалуйста, убедитесь, что backend сервер запущен."
            };
            setMessages(prev => [...prev, errorMessage]);
        } finally {
            setIsLoading(false);
            if (fileInputRef.current) {
                fileInputRef.current.value = '';
            }
        }
    };

    return (
        <div className="container">
            <div className="chat-container">
                <header className="chat-header">
                    <div className="logo-container">
                        <img src="/clown_logo.svg" alt="Clown Analytics Logo" />
                    </div>
                    <div>
                        <h1>Forte Business Analytics</h1>
                        <div className="status-badge">
                            <span className={`status-indicator ${health.status === 'healthy' ? 'healthy' : 'degraded'}`}></span>
                            {health.status === 'healthy' ? 'Online Agent' : 'Degraded'}
                            {health.latency ? ` · ~${health.latency} мс` : ''}
                        </div>
                    </div>
                    <button
                        onClick={() => setShowRequirementsPanel(true)}
                        className="requirements-button"
                        disabled={!sessionId || messages.length < 3}
                        title="Сгенерировать документ требований"
                    >
                        <FileText size={20} />
                        Создать документ
                    </button>
                </header>

                {errorBanner && (
                    <div className="banner warning">
                        <ShieldAlert size={16} />
                        {errorBanner}
                    </div>
                )}

                <div className="prompt-chips">
                    {suggestedPrompts.map((p) => (
                        <button
                            key={p}
                            className="chip"
                            onClick={() => setInputValue(p)}
                            type="button"
                            disabled={isLoading}
                        >
                            {p}
                        </button>
                    ))}
                </div>

                {kpi && (
                    <div className="kpi-cards">
                        <div className="kpi-card">
                            <span>p50 BRD (мс)</span>
                            <strong>{kpi.requirements_p50_ms || '—'}</strong>
                        </div>
                        <div className="kpi-card">
                            <span>p50 Артефакты (мс)</span>
                            <strong>{kpi.artifact_p50_ms || '—'}</strong>
                        </div>
                        <div className="kpi-card">
                            <span>CSAT</span>
                            <strong>{kpi.csat_avg ? `${kpi.csat_avg} (${kpi.csat_count})` : '—'}</strong>
                        </div>
                        {kpi.demo_mode && (
                            <div className="kpi-card">
                                <span>Режим</span>
                                <strong>Demo</strong>
                            </div>
                        )}
                    </div>
                )}

                <div className="messages-area">
                    {messages.map((msg) => (
                        <div key={msg.id} className={`message ${msg.type}`}>
                            <div className="message-content">
                                {msg.type === 'agent' && (
                                    <div className="icon-wrapper">
                                        <Bot size={20} className="text-accent" />
                                    </div>
                                )}
                                <div>
                                    <div className="markdown-content">
                                        <ReactMarkdown>{msg.content}</ReactMarkdown>
                                    </div>
                                    {msg.fileName && (
                                        <div className="text-xs text-gray-500 mt-1">
                                            Attached: {msg.fileName}
                                        </div>
                                    )}
                                    {msg.image && (
                                        <div className="mt-3 rounded-lg overflow-hidden border border-gray-200">
                                            <img
                                                src={`data:image/png;base64,${msg.image}`}
                                                alt="Generated Chart"
                                                style={{ maxWidth: '100%', display: 'block' }}
                                            />
                                        </div>
                                    )}
                                </div>
                                {msg.type === 'user' && (
                                    <div className="icon-wrapper">
                                        <User size={20} />
                                    </div>
                                )}
                            </div>
                        </div>
                    ))}
                    {isLoading && (
                        <div className="message agent">
                            <div className="message-content">
                                <div className="icon-wrapper">
                                    <Bot size={20} className="text-accent" />
                                </div>
                                <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', color: 'var(--text-secondary)' }}>
                                    <Loader2 className="animate-spin" size={16} />
                                    Analyzing...
                                </div>
                            </div>
                        </div>
                    )}
                    <div ref={messagesEndRef} />
                </div>

                <form className="input-area" onSubmit={handleSendMessage}>
                    <input
                        type="file"
                        ref={fileInputRef}
                        onChange={handleFileChange}
                        style={{ display: 'none' }}
                        accept=".xlsx,.xls"
                    />
                    <button
                        type="button"
                        className="attach-button"
                        onClick={() => fileInputRef.current?.click()}
                        title="Attach Excel file"
                    >
                        <svg xmlns="http://www.w3.org/2000/svg" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                            <path d="m21.44 11.05-9.19 9.19a6 6 0 0 1-8.49-8.49l9.19-9.19a4 4 0 0 1 5.66 5.66l-9.2 9.19a2 2 0 0 1-2.83-2.83l8.49-8.48" />
                        </svg>
                    </button>
                    {selectedFile && (
                        <div className="selected-file-badge">
                            {selectedFile.name}
                            <button
                                type="button"
                                onClick={() => {
                                    setSelectedFile(null);
                                    if (fileInputRef.current) fileInputRef.current.value = '';
                                }}
                                className="remove-file"
                            >
                                ×
                            </button>
                        </div>
                    )}
                    <input
                        type="text"
                        className="chat-input"
                        placeholder="Describe a business situation or ask for analysis..."
                        value={inputValue}
                        onChange={(e) => setInputValue(e.target.value)}
                        disabled={isLoading}
                    />
                    <button type="submit" className="send-button" disabled={isLoading || (!inputValue.trim() && !selectedFile)}>
                        <Send size={20} />
                    </button>
                </form>
            </div>

            {showRequirementsPanel && sessionId && (
                <RequirementsPanel
                    sessionId={sessionId}
                    onClose={() => setShowRequirementsPanel(false)}
                />
            )}
        </div>
    );
};

export default ChatInterface;
