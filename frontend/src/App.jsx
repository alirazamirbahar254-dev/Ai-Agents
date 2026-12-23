import './App.css';
import {B_url} from './config.js' 

import { getValidToken, redirectToLogin } from './services/auth.js'
import {useEffect, useRef, useState} from 'react'
import Sidebar from "./components/sidebar/Sidebar.jsx";
import MessageList from "./components/MessageList.jsx";
import ConnectMCP from "./components/ConnectMCP.jsx";

import { ArrowUp,Square,Plus, Mic, X } from 'lucide-react';

function App (){
   
    const [sidebarOpen, setSidebarOpen] = useState(false)
    const [message, setMessage] = useState("")
    const [messages, setMessages] = useState([])
    const [selectedFile, setSelectedFile] = useState(null)
    const [chatId, setChatId] = useState(null);
    const [showMCP, setShowMCP] = useState(false)
    const abortControllerRef = useRef(null)
    const stopGeneration = () => {
    abortControllerRef.current?.abort()
}
    const isPending =  messages.some( message => message.role === "assistant" && message.pending === true)
    
    // opens a popup to conferm connection with calender 
    const [showCalendarPopup, setShowCalendarPopup] = useState(false)
    useEffect(() => {
    const params = new URLSearchParams(window.location.search)

    if (params.get("calendar_connected") === "true") {
        setShowCalendarPopup(true)
        window.history.replaceState({}, document.title, window.location.pathname)
    }
}, [])

    const fileInputRef = useRef(null)
    const textareaRef = useRef(null)
    const requestIdRef = useRef(0)
    const mascotRef = useRef(null)
    const pointerPositionRef = useRef(null)
    
    const handlePointerMove = (event) => {
        pointerPositionRef.current = { x: event.clientX, y: event.clientY }
    }

    const handlePointerLeave = () => {
        pointerPositionRef.current = null
    }

    useEffect(() => {
        if (messages.length > 0 || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return

        const eyes = Array.from(mascotRef.current?.querySelectorAll(".welcome-eye") ?? [])
        const pupils = eyes.flatMap((eye) => {
            const pupil = eye.querySelector(".welcome-pupil")
            return pupil ? [{ eye, pupil, x: 0, y: 0 }] : []
        })

        const startedAt = performance.now()
        let lastFrame = startedAt
        let animationFrame

        const animateEyes = (now) => {
            const elapsed = (now - startedAt) / 1000
            const easing = 1 - Math.exp(-Math.min(now - lastFrame, 64) / 90)
            lastFrame = now

            pupils.forEach((gaze) => {
                const bounds = gaze.eye.getBoundingClientRect()
                const pointer = pointerPositionRef.current
                const targetX = pointer
                    ? Math.max(-3, Math.min(3, (pointer.x - (bounds.left + bounds.width / 2)) / 20))
                    : Math.sin(elapsed * 0.65) * 2.5
                const targetY = pointer
                    ? Math.max(-3, Math.min(3, (pointer.y - (bounds.top + bounds.height / 2)) / 20))
                    : Math.sin(elapsed * 0.5 + 1.2) * 1.5

                gaze.x += (targetX - gaze.x) * easing
                gaze.y += (targetY - gaze.y) * easing
                gaze.pupil.style.transform = `translate(${gaze.x}px, ${gaze.y}px)`
            })

            animationFrame = requestAnimationFrame(animateEyes)
        }

        animationFrame = requestAnimationFrame(animateEyes)
        return () => cancelAnimationFrame(animationFrame)
    }, [messages.length])

    const sendMessage = async (editedMessage = null, editIndex = null) => {
        const token = getValidToken()
        if (!token) {
            redirectToLogin()
            return
        }

        if (isPending && editIndex === null) return;
  
    const outgoingMessage = editedMessage !== null ? editedMessage : message;

        if (!(typeof outgoingMessage === "string" ? outgoingMessage.trim() : "").length && !selectedFile) return;

        const requestId = ++requestIdRef.current
       setMessages((currentMessages) => {

    if (editIndex !== null) {
    const updatedMessages = currentMessages.filter(
        (_, index) => index !== editIndex
    );

    return [
        ...updatedMessages,
        { ...currentMessages[editIndex], content: outgoingMessage },
        { role: "assistant", content: "", pending: true, requestId }
    ];
}

        return [
            ...currentMessages,
            { role: "user", content: outgoingMessage, file: selectedFile },
            { role: "assistant", content: "", pending: true, requestId }
        ];
    });
            
        setMessage("")
        if (textareaRef.current) {
            textareaRef.current.style.height = '40px'
            textareaRef.current.style.overflowY = 'hidden'
        }
       
        // creating a controller
        abortControllerRef.current = new AbortController()
        console.log("Selected File:", selectedFile);
        const formData = new FormData();
        
        formData.append("message", outgoingMessage);

        if (chatId) {
            formData.append("chat_id", chatId);
        }

        if (selectedFile) {
            formData.append("file", selectedFile);
        }
                setSelectedFile(null)


        try {
            console.log("FETCH START");
            const result = await fetch(`${B_url}/chat`, {
                method: "POST",
                headers: {
                    
                    Authorization: `Bearer ${token}`
                },
                signal: abortControllerRef.current.signal,
                body: formData
            });

            if (result.status === 401) {
                redirectToLogin()
                return
            }

            if (!result.ok) {
                throw new Error(`Chat request failed with status ${result.status}`)
            }

            const data = await result.json()
            setChatId(data.chat_id);
          
            setMessages((currentMessages) => currentMessages.map((item) =>
                item.requestId === requestId
                    ? { ...item, content: data.response, pending: false }
                    : item
            ))

        } catch (error) {
            if (error.name === "AbortError") { 
                  setMessages((currentMessages) => currentMessages.map((item) =>
                item.requestId === requestId
                    ? { ...item, content: "You Stopped" , pending: false }
                    : item
            ))
          }else{
            
            setMessages((currentMessages) => currentMessages.map((item) =>
                item.requestId === requestId
                    ? { ...item, content: "The agent couldn't reply. Please try again.", pending: false }
                    : item
            ))
            throw error
        }

            }
    }

    return (
        <>
        <div
            className={`app ${sidebarOpen ? "sidebar-open" : ""}`}
            onPointerMove={messages.length === 0 ? handlePointerMove : undefined}
            onPointerLeave={messages.length === 0 ? handlePointerLeave : undefined}
        >

            <Sidebar 

                isOpen={sidebarOpen}
                onToggle={() => setSidebarOpen((open) => !open)}
                chatId={chatId}
                isChatPending={messages.some((item) => item.pending)}
                setMessages={setMessages}
                setChatId={setChatId}
                setShowMCP={setShowMCP}
                
            />

        <main className="min-w-0 flex h-[calc(100vh-40px)] min-h-0 flex-1 flex-col w-full items-center">
        <div className="flex min-h-0 w-full flex-1 flex-col items-center overflow-y-auto">
        {messages.length === 0 ? (
            <div className="flex w-full flex-1 flex-col items-center justify-center gap-4 px-6 pt-70 text-center">
                <div className="welcome-mascot select-none" ref={mascotRef} aria-hidden="true">
                    <div className="welcome-face">
                        <div className="welcome-eyes">
                            <span className="welcome-eye"><span className="welcome-pupil" /></span>
                            <span className="welcome-eye"><span className="welcome-pupil" /></span>
                        </div>

                        <div className="welcome-expression">
                            <span className="welcome-cheek" />
                            <span className="welcome-smile" />
                            <span className="welcome-cheek" />
                        </div>
                    </div>
                </div>
                <h2 className="welcome-content-width select-none text-2xl font-bold leading-tight tracking-tight text-indigo-600 sm:text-3xl md:text-4xl lg:text-5xl">
                    Hello! How can I help you today?
                </h2>
            </div>
        ) : (
            <div className="box-border flex min-w-0 flex-col welcome-content-width">
                <MessageList messages={messages} setMessages={setMessages} onSendEdit={sendMessage}/>
            </div>
        )}

        </div>

        {/* input container  */}
        <div className="flex flex-col self-stretch shrink-0 min-w-0 justify-end">
        {selectedFile && (
            <div className="mb-2 flex w-fit max-w-full items-center gap-2 self-center rounded-lg border border-slate-200 bg-white p-2 text-sm text-slate-700 shadow-sm">
                {selectedFile.type.startsWith("image/") ? (
                    <img
                        className="h-12 w-12 shrink-0 rounded object-cover"
                        src={URL.createObjectURL(selectedFile)}
                        alt={selectedFile.name}
                    />
                ) : null}
                <span className="min-w-0 truncate">{selectedFile.name}</span>
                <button className="text-red-500 cursor-pointer" onClick={() => {
                    setSelectedFile(null)
                }}><X size={10}/></button>
            </div>
        )}

        <div className="chat welcome-content-width self-center"> 
            <button id="plus-icon" onClick={() => {
            fileInputRef.current?.click()

            }}><Plus size={23} /></button>
            <input
            type="file"
            ref={fileInputRef}
            hidden
            onChange={(e) => {
                setSelectedFile(e.target.files[0])
            }}
            ></input>

            <textarea
                ref={textareaRef}
                placeholder="Ask me anything..."
                rows={1}
                value={message}
                onKeyDown={(event) => {
                    if (event.key === 'Enter' && !event.shiftKey) {
                        event.preventDefault()
                        sendMessage()
                    }
                }}

                onChange={(event) => {
                    setMessage(event.target.value)
                    const textarea = event.currentTarget;
                    textarea.style.height = 'auto';
                    textarea.style.height = `${Math.min(textarea.scrollHeight, 200)}px`;
                    textarea.style.overflowY = textarea.scrollHeight > 200 ? 'auto' : 'hidden';
                }}
            />
            
            <button id="mic"><Mic size={23}fill="white"/></button>
            <button id="arrow-icon" onClick={isPending ? stopGeneration : () =>  sendMessage()}> {isPending ? <Square size={18} fill="white" /> : <ArrowUp size={23} />}</button>
            
        </div>
        </div>
        </main> 

        {showMCP && (<ConnectMCP onClose={() => setShowMCP(false)} />)}
                                                        
    {showCalendarPopup && ( 
        <div className="fixed inset-0 flex items-center justify-center bg-black/50 z-50">
  <div className="bg-white dark:bg-gray-900 rounded-xl p-6 w-full max-w-md shadow-xl">

    <div className="text-center">
      <div className="text-4xl mb-3">✅</div>

      <h2 className="text-xl font-semibold text-indigo-600">
        Google Calendar Connected!
      </h2>

      <p className="text-gray-500 mt-8">
        Now You Can:
      </p>
    </div>

    <div className="mt-5 mb-8 pt-4 space-y-3 text-gray-700 dark:text-gray-200">
      <p>📅 Create a new event</p>
      <p>📋 Show my upcoming events</p>
      <p>🕒 Check my availability</p>
      <p>✏️ Update an event</p>
      <p>🗑️ Delete an event</p>
    </div>
<div className="mt-10 pt-5">
    <button
      onClick={() => setShowCalendarPopup(false)}
      className="w-full mt-8 bg-indigo-600 text-white py-2 rounded-lg hover:bg-blue-700"
    >

      Got it
    </button>
  </div>
  </div>
</div>
    )}
</div>
</>
    )
}
export default App
