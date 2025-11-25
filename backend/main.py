from fastapi import FastAPI, UploadFile, File, Form, Body
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from services.analytics_engine import analytics_engine
from services.requirements_generator import requirements_generator
from services.confluence_integration import confluence_integration
import pandas as pd
import io
from typing import Optional, List, Dict
from datetime import datetime
import time
from statistics import mean
import os
import uuid

app = FastAPI(title="Business Analytics Agent API")

# Configure CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # In production, replace with specific frontend origin
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

from services.code_executor import code_executor

# In-memory session storage (в продакшене использовать Redis или БД)
sessions = {}
DEMO_MODE = os.getenv("DEMO_MODE", "false").lower() == "true"
DEMO_CHAT_RESPONSE = (
    "Понял задачу. Предлагаю фокусироваться на автоматизации проверки кредитных заявок.\n\n"
    "- Цель: сократить SLA с 5 до 2 дней\n- KPI: NPS +10 пп, время обработки <= 48ч\n"
    "- Интеграции: ABS, CRM, скоринг, eGov\n- Риски: качество данных, SLA внешних сервисов\n\n"
    "Могу сгенерировать черновик требований и Use Cases — подтвердите детали?"
)
DEMO_REQUIREMENTS = {
    "goal": "Автоматизация проверки кредитных заявок",
    "description": "Цифровизация процесса скоринга для розничных клиентов с интеграцией внешних сервисов.",
    "scope_in": ["Загрузка заявки", "Проверка документов", "Скоринг", "Уведомление клиента"],
    "scope_out": ["Инкассация", "Колл-центр post-sales"],
    "business_rules": [
        "Скоринг выполняется < 30 секунд",
        "Повторная заявка блокируется в течение 24 часов",
        "Документы проверяются на актуальность не старше 30 дней",
        "Логирование всех решений с причиной",
        "Данные клиентов хранятся по требованиям НБК"
    ],
    "kpi": ["SLA заявки <= 48 часов", "Одобрение +12%", "Снижение ручных проверок -40%"],
    "stakeholders": ["Head of Retail", "Риск-менеджер", "Операционный менеджер", "IT архитектор"],
    "functional_requirements": ["Создать заявку", "Автопроверка KYC", "Вычисление скоринг-балла", "Уведомление о решении"],
    "non_functional_requirements": ["Доступность 99.5%", "Время ответа API <= 500 мс", "Аудит действий"],
    "risks": ["Недоступность внешних API", "Некорректные данные клиентов", "Перегрузка в пиковые часы"],
    "integrations": ["ABS", "CRM", "eGov API", "Скоринговый сервис"],
    "use_cases": [
        {
            "title": "Обработка заявки клиента",
            "actor": "Клиент",
            "preconditions": "Клиент авторизован в мобильном приложении",
            "main_flow": [
                "Клиент заполняет анкету и загружает документы",
                "Система проверяет валидность и полноту данных",
                "Скоринговый сервис рассчитывает балл",
                "ABS получает результат и принимает решение",
                "Клиент получает уведомление"
            ],
            "alternative_flows": ["Документы некорректны — запросить повторную загрузку"],
            "postconditions": "Решение зафиксировано, лог создан",
            "exceptions": ["Ошибка внешнего сервиса — перевести в ручную обработку"]
        }
    ],
    "user_stories": [
        {
            "story": "Как риск-менеджер, я хочу видеть причину отказа, чтобы обосновывать решения регулятору.",
            "acceptance_criteria": ["В карточке заявки есть поле 'Причина'", "Логи сохраняются 90 дней"]
        }
    ],
    "diagram_code": "flowchart LR\n  Client -->|заполнение| CRM\n  CRM --> Scoring\n  Scoring --> ABS\n  ABS -->|решение| CRM\n  CRM -->|уведомление| Client",
    "version": "demo",
    "generated_at": datetime.now().isoformat()
}
metrics = {
    "chat_calls": 0,
    "chat_errors": 0,
    "chat_latencies": [],
    "requirements_success": 0,
    "requirements_errors": 0,
    "requirements_latencies": [],
    "artifact_success": 0,
    "artifact_errors": 0,
    "artifact_latencies": [],
    "csat_scores": [],  # rating 1-5
}

def _record_latency(bucket: List[float], value: float, max_len: int = 200):
    """Keep a bounded list of latencies to avoid memory leaks."""
    bucket.append(value)
    if len(bucket) > max_len:
        del bucket[:len(bucket)-max_len]

class ChatResponse(BaseModel):
    response: str
    image: Optional[str] = None
    session_id: Optional[str] = None

class RequirementsRequest(BaseModel):
    session_id: str
    project_name: str
    additional_context: Optional[Dict] = None

class RequirementsResponse(BaseModel):
    success: bool
    requirements: Optional[Dict] = None
    document: Optional[str] = None
    error: Optional[str] = None

class ArtifactsRequest(BaseModel):
    requirements: Dict
    artifact_type: str  # "use_cases", "user_stories", "process_diagram"

class ArtifactsResponse(BaseModel):
    success: bool
    artifacts: Optional[List] = None
    diagram: Optional[str] = None
    error: Optional[str] = None

class ConfluencePublishRequest(BaseModel):
    project_name: str
    document: str
    
class ConfluencePublishResponse(BaseModel):
    success: bool
    page_url: Optional[str] = None
    error: Optional[str] = None

class CSATRequest(BaseModel):
    rating: int  # 1-5
    goal_met: Optional[bool] = None
    comment: Optional[str] = None

@app.get("/")
async def root():
    return {
        "message": "Business Analytics Agent API is running",
        "version": "2.0",
        "features": [
            "Chat with AI analyst",
            "Generate business requirements",
            "Create use cases and user stories",
            "Generate process diagrams",
            "Confluence integration"
        ]
    }

@app.post("/chat", response_model=ChatResponse)
async def chat(
    message: str = Form(...),
    file: Optional[UploadFile] = File(None),
    session_id: Optional[str] = Form(None)
):
    """
    Endpoint to interact with the Business Analytics Agent.
    Accepts a message and an optional file (Excel).
    Maintains conversation history via session_id.
    """
    
    # Создаем или получаем сессию
    if not session_id:
        session_id = str(uuid.uuid4())
        sessions[session_id] = {
            "created_at": datetime.now().isoformat(),
            "messages": [],
            "context": {}
        }
    
    session = sessions.get(session_id, {
        "created_at": datetime.now().isoformat(),
        "messages": [],
        "context": {}
    })
    
    start_time = time.time()
    data_context = None
    if file:
        try:
            contents = await file.read()
            df = pd.read_excel(io.BytesIO(contents))
            # Create a summary of the dataframe
            buffer = io.StringIO()
            df.info(buf=buffer)
            info_str = buffer.getvalue()
            
            data_context = f"File Name: {file.filename}\n"
            data_context += f"Columns: {', '.join(map(str, df.columns))}\n"
            data_context += f"First 5 rows:\n{df.head().to_string()}\n"
            data_context += f"Description:\n{df.describe().to_string()}\n"
            data_context += f"Info:\n{info_str}"
            
            session["context"]["last_file"] = file.filename
            session["context"]["file_data"] = data_context
        except Exception as e:
            return ChatResponse(
                response=f"Ошибка обработки файла: {str(e)}",
                session_id=session_id
            )

    # Сохраняем сообщение пользователя
    session["messages"].append({
        "role": "user",
        "content": message,
        "timestamp": datetime.now().isoformat()
    })

    if DEMO_MODE:
        text_response = DEMO_CHAT_RESPONSE
        code = None
    else:
        analysis_result = analytics_engine.analyze(
            query=message, 
            data_context=data_context,
            conversation_history=session["messages"]
        )
        text_response = analysis_result["text"]
        code = analysis_result["code"]
    
    # Сохраняем ответ ассистента
    session["messages"].append({
        "role": "assistant",
        "content": text_response,
        "timestamp": datetime.now().isoformat()
    })
    
    sessions[session_id] = session
    
    image_base64 = None
    if code:
        try:
            image_base64 = code_executor.execute_plot_code(code)
        except Exception as e:
            text_response += f"\n\n[Ошибка генерации графика: {str(e)}]"

    latency = time.time() - start_time
    metrics["chat_calls"] += 1
    _record_latency(metrics["chat_latencies"], latency)

    return ChatResponse(
        response=text_response,
        image=image_base64,
        session_id=session_id
    )

@app.post("/generate-requirements", response_model=RequirementsResponse)
async def generate_requirements(request: RequirementsRequest):
    """
    Генерирует документ бизнес-требований на основе диалога.
    """
    
    session = sessions.get(request.session_id)
    if not session:
        return RequirementsResponse(
            success=False,
            error="Сессия не найдена. Пожалуйста, начните диалог сначала."
        )
    
    success = False
    try:
        start_time = datetime.now()
        
        if DEMO_MODE:
            session["requirements"] = DEMO_REQUIREMENTS
            session["requirements_document"] = requirements_generator.format_requirements_document(DEMO_REQUIREMENTS)
            sessions[request.session_id] = session
            success = True
            requirements = DEMO_REQUIREMENTS
            return RequirementsResponse(
                success=True,
                requirements=DEMO_REQUIREMENTS,
                document=session["requirements_document"]
            )

        # Генерируем требования
        requirements = requirements_generator.generate_business_requirements(
            conversation_history=session["messages"],
            context=request.additional_context or session.get("context", {})
        )
        
        if "error" in requirements:
            return RequirementsResponse(
                success=False,
                error=requirements["error"]
            )
        
        # Форматируем документ
        document = requirements_generator.format_requirements_document(requirements)
        
        # Сохраняем в сессию
        session["requirements"] = requirements
        session["requirements_document"] = document
        sessions[request.session_id] = session
        
        end_time = datetime.now()
        generation_time = (end_time - start_time).total_seconds()
        
        return RequirementsResponse(
            success=True,
            requirements=requirements,
            document=document
        )
        
    except Exception as e:
        return RequirementsResponse(
            success=False,
            error=f"Ошибка генерации требований: {str(e)}"
        )
    finally:
        latency = (datetime.now() - start_time).total_seconds()
        _record_latency(metrics["requirements_latencies"], latency)
        if locals().get("requirements") and "error" not in locals()["requirements"]:
            metrics["requirements_success"] += 1
            success = True
        if not success:
            metrics["requirements_errors"] += 1

@app.post("/generate-artifacts", response_model=ArtifactsResponse)
async def generate_artifacts(request: ArtifactsRequest):
    """
    Генерирует аналитические артефакты (Use Cases, User Stories, диаграммы).
    """
    
    try:
        start_time = time.time()
        if DEMO_MODE:
            if request.artifact_type == "use_cases":
                artifacts = DEMO_REQUIREMENTS.get("use_cases", [])
                return ArtifactsResponse(success=True, artifacts=DEMO_REQUIREMENTS.get("use_cases", []))
            if request.artifact_type == "user_stories":
                artifacts = DEMO_REQUIREMENTS.get("user_stories", [])
                return ArtifactsResponse(success=True, artifacts=DEMO_REQUIREMENTS.get("user_stories", []))
            if request.artifact_type == "process_diagram":
                diagram = DEMO_REQUIREMENTS.get("diagram_code", "")
                return ArtifactsResponse(success=True, diagram=DEMO_REQUIREMENTS.get("diagram_code", ""))
            return ArtifactsResponse(success=False, error=f"Неизвестный тип артефакта: {request.artifact_type}")

        if request.artifact_type == "use_cases":
            artifacts = requirements_generator.generate_use_cases(request.requirements)
            return ArtifactsResponse(success=True, artifacts=artifacts)
            
        elif request.artifact_type == "user_stories":
            artifacts = requirements_generator.generate_user_stories(request.requirements)
            return ArtifactsResponse(success=True, artifacts=artifacts)
            
        elif request.artifact_type == "process_diagram":
            diagram = requirements_generator.generate_process_diagram_code(request.requirements)
            return ArtifactsResponse(success=True, diagram=diagram)
            
        else:
            return ArtifactsResponse(
                success=False,
                error=f"Неизвестный тип артефакта: {request.artifact_type}"
            )
            
    except Exception as e:
        return ArtifactsResponse(
            success=False,
            error=f"Ошибка генерации артефактов: {str(e)}"
        )
    finally:
        latency = time.time() - locals().get("start_time", time.time())
        _record_latency(metrics["artifact_latencies"], latency)
        if "artifacts" in locals() or "diagram" in locals():
            metrics["artifact_success"] += 1
        else:
            metrics["artifact_errors"] += 1

@app.post("/publish-to-confluence", response_model=ConfluencePublishResponse)
async def publish_to_confluence(request: ConfluencePublishRequest):
    """
    Публикует документ бизнес-требований в Confluence.
    """
    
    try:
        if DEMO_MODE:
            return ConfluencePublishResponse(
                success=True,
                page_url="https://demo.confluence/BA/DEMO-BRD"
            )
        result = confluence_integration.create_requirements_page(
            requirements_doc=request.document,
            project_name=request.project_name
        )
        
        if result.get("success"):
            return ConfluencePublishResponse(
                success=True,
                page_url=result.get("page_url")
            )
        else:
            return ConfluencePublishResponse(
                success=False,
                error=result.get("error", "Неизвестная ошибка")
            )
            
    except Exception as e:
        return ConfluencePublishResponse(
            success=False,
            error=f"Ошибка публикации в Confluence: {str(e)}"
        )

@app.get("/session/{session_id}")
async def get_session(session_id: str):
    """
    Получает информацию о сессии.
    """
    session = sessions.get(session_id)
    if not session:
        return {"error": "Сессия не найдена"}
    
    return {
        "session_id": session_id,
        "created_at": session.get("created_at"),
        "message_count": len(session.get("messages", [])),
        "has_requirements": "requirements" in session
    }

@app.post("/session/{session_id}/csat")
async def submit_csat(session_id: str, feedback: CSATRequest):
    """
    Фиксирует обратную связь пользователя (CSAT/goal_met) для аналитики.
    """
    if feedback.rating < 1 or feedback.rating > 5:
        return {"success": False, "error": "Оценка должна быть от 1 до 5"}
    session = sessions.get(session_id)
    if not session:
        return {"success": False, "error": "Сессия не найдена"}
    session.setdefault("feedback", []).append({
        "rating": feedback.rating,
        "goal_met": feedback.goal_met,
        "comment": feedback.comment,
        "timestamp": datetime.now().isoformat()
    })
    _record_latency(metrics["csat_scores"], feedback.rating, max_len=500)
    return {"success": True}

@app.get("/health")
async def health_check():
    """
    Проверка состояния сервиса и его компонентов.
    """
    return {
        "status": "healthy",
        "timestamp": datetime.now().isoformat(),
        "active_sessions": len(sessions),
        "confluence_enabled": confluence_integration.enabled,
        "demo_mode": DEMO_MODE,
        "avg_chat_latency_ms": round(mean(metrics["chat_latencies"])*1000, 1) if metrics["chat_latencies"] else None,
        "avg_requirements_latency_ms": round(mean(metrics["requirements_latencies"])*1000, 1) if metrics["requirements_latencies"] else None
    }

@app.get("/test-confluence")
async def test_confluence():
    """
    Тестовый endpoint для проверки подключения к Confluence.
    """
    if not confluence_integration.enabled:
        return {
            "success": False,
            "error": "Confluence integration is not configured",
            "config": {
                "base_url": bool(confluence_integration.base_url),
                "username": bool(confluence_integration.username),
                "api_token": bool(confluence_integration.api_token),
                "space_key": confluence_integration.space_key
            }
        }
    
    return {
        "success": True,
        "message": "Confluence integration is configured",
        "config": {
            "base_url": confluence_integration.base_url,
            "username": confluence_integration.username,
            "space_key": confluence_integration.space_key,
            "api_token_set": bool(confluence_integration.api_token)
        }
    }

@app.get("/confluence-spaces")
async def get_confluence_spaces():
    """
    Получает список доступных Confluence Spaces.
    """
    result = confluence_integration.get_spaces()
    return result

@app.get("/metrics")
async def get_metrics():
    """Возвращает агрегированные метрики для контроля SLA/качества."""
    return {
        "chat_calls": metrics["chat_calls"],
        "chat_errors": metrics["chat_errors"],
        "chat_p50_ms": round(mean(metrics["chat_latencies"])*1000, 1) if metrics["chat_latencies"] else None,
        "requirements_success": metrics["requirements_success"],
        "requirements_errors": metrics["requirements_errors"],
        "requirements_p50_ms": round(mean(metrics["requirements_latencies"])*1000, 1) if metrics["requirements_latencies"] else None,
        "artifact_success": metrics["artifact_success"],
        "artifact_errors": metrics["artifact_errors"],
        "artifact_p50_ms": round(mean(metrics["artifact_latencies"])*1000, 1) if metrics["artifact_latencies"] else None,
        "csat_avg": round(mean(metrics["csat_scores"]), 2) if metrics["csat_scores"] else None,
        "csat_count": len(metrics["csat_scores"]),
        "demo_mode": DEMO_MODE
    }
