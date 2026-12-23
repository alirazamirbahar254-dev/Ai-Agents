import "./Sidebar.css";
import apirequest from '../../services/api.js'
import { getValidToken, redirectToLogin } from "../../services/auth.js";
import { B_url } from "../../config.js";
import {Bot, Search, PanelLeft, MessageSquarePlus, CalendarClock, Network, CalendarDays, History, LogOut, Trash2} from 'lucide-react';
import {useEffect, useRef, useState} from 'react'

function Sidebar({isOpen, onToggle, chatId, isChatPending, setMessages, setChatId, setShowMCP}){

  const [Titles, setTitles] = useState([]);
  const [showTitles, setShowTitles] = useState(true);
  const [connectingCalendar, setConnectingCalendar] = useState(false);
  const [calendarConnected, setCalendarConnected] = useState(null);
  const [showDeletePopup, setShowDeletePopup] = useState(false);
  const [chatToDelete, setChatToDelete] = useState(null);
  const navigationRequestRef = useRef(0);
  
  async function deleteChat(chatId) {
  try {
    const result = await apirequest(
      `delete_chat?chat_id=${chatId}`,
      "DELETE",
      {
        "Content-Type": "application/json"
      }
    );
     setTitles((currentTitles) =>
      currentTitles.filter(
        (chat) => Number(chat[0]) !== Number(chatId)
      )
    );
  } catch (error) {
    console.error("Error deleting chat:", error);
  }
}


    async function fetchTitles() {
      const data = await apirequest("chat_titles");
      return data.chat_titles;
    }
    
useEffect(() => {
    let active = true;

    apirequest("google/status")
      .then((status) => {
        if (active) setCalendarConnected(status.connected);
      })
      .catch((error) => {
        console.error("Error checking Google Calendar connection:", error);
        if (active) setCalendarConnected(false);
      });

    fetchTitles()
      .then((titles) => {
        if (active) setTitles(titles);
      })
      .catch((error) => console.error("Error fetching chat titles:", error));

    return () => {
      active = false;
    };
  }, []);
  
    return(
        <>
    <div className={`sidebar-collapse-control ${isOpen ? "is-open" : "is-closed"}`}>
      <button
        id="toggle_sibar"
        aria-label={isOpen ? "Collapse sidebar" : "Open sidebar"}
        aria-expanded={isOpen}
        onClick={onToggle}
      >

        <PanelLeft size={18}/>
      </button>
    </div>

    <div className={ `sidebar ${isOpen ? "flex" :"hidden"}`}>
    <div className="header">
    <div className="sidebar_brand">
      <span className="sidebar_brand-icon" aria-hidden="true">
        <Bot size={21} strokeWidth={2.2} />
      </span>
      <span className="sidebar_brand-name">AI Agent</span>
    </div>

    <div className="sidebar_btn cursor-pointer">
    <button id="search"><Search size={18}/></button>
    
    </div>
   </div>
   <div>

    <button id="new_chat" disabled={isChatPending} onClick={async () => {
    const previousChatId = chatId;
    navigationRequestRef.current += 1;
    setChatId(null);
    setMessages([]);
    onToggle();

    try {
      await apirequest(
        "switch_chat",
        "POST",
        { "content-type": "application/json" },
        { previous_chat_id: previousChatId }
      );
      setTitles(await fetchTitles());
    } catch (error) {
      console.error("Failed to switch chat context", error);
    }
    }}>

      <MessageSquarePlus size={18} />
      <span>New Chat</span>
    </button>

    <button id="scheduled">
      <CalendarClock size={18} />
      <span>Scheduled</span>
    </button>

    {calendarConnected !== null && (
    <button
      id="connect_calendar"
      type="button"
      aria-label={calendarConnected ? "Reconnect Google Calendar" : "Connect Google Calendar"}
      disabled={connectingCalendar}
      onClick={async () => {
        const token = getValidToken();
        if (!token) {
          redirectToLogin();
          return;
        }

        setConnectingCalendar(true);
        try {
          const isLocal = window.location.hostname === "localhost" ||
            window.location.hostname === "127.0.0.1";
          if (!isLocal) {
            const form = document.createElement("form");
            form.method = "POST";
            form.action = `${B_url}/google/login`;

            const tokenInput = document.createElement("input");
            tokenInput.type = "hidden";
            tokenInput.name = "access_token";
            tokenInput.value = token;
            form.appendChild(tokenInput);
            document.body.appendChild(form);
            form.submit();
            return;
          }

          const response = await fetch(`${B_url}/google/login`, {
            method: "GET",
            headers: { Authorization: `Bearer ${token}` },
            credentials: "include"
          });

          if (response.status === 401) {
            redirectToLogin();
            return;
          }
          if (!response.ok) {
            let detail = `Google login failed with status ${response.status}`;
            try {
              const errorData = await response.json();
              if (errorData.detail) detail = errorData.detail;
            } catch {
              console.warn("Could not parse Google login error response");
            }
            throw new Error(detail);
          }

          const data = await response.json();
          window.location.assign(data.authorization_url);
        } catch (error) {
          console.error("Failed to start Google Calendar connection:", error);
          setConnectingCalendar(false);
        }
      }}
    >
      <CalendarDays size={18} />
     
      <span>
        {connectingCalendar
          ? "Connecting..."
          : calendarConnected
            ? "Calendar"
            : "Calendar"}
      </span>
    </button>
    )}

    <button id="mcp" onClick={() => setShowMCP(true)}>
    <Network size={18} />
    <span>Connect MCP</span>
    </button>

    <button id="logout" onClick={redirectToLogin}>
      <LogOut size={18} />
      <span>Logout</span>
    </button>

    <button id="History">
      <History size={18} />
      <span>History</span>
    </button>
    
    {showTitles && (
    <div className= "chat_titles relative top-5 max-h-[calc(100vh-200px)] overflow-y-auto scrollbar-thin scrollbar-thumb-gray-300 scrollbar-track-gray-100 -mr-2">
     {
      Titles.map((chat) => (
      <div key={chat[0]} aria-disabled={isChatPending} className={`group chat_title_item px-3 py-2 mb-2 rounded-lg text-sm font-medium cursor-pointer transition-colors hover:bg-[var(--accent-soft)] ${Titles[0] === chat ? "bg-[var(--accent-soft)]" : ""}`}onClick={async () => {
        const previousChatId = chatId;
        if (isChatPending || chat[0] === previousChatId) return;
        const requestId = ++navigationRequestRef.current;

        if (previousChatId !== null) {
          apirequest(
            "switch_chat",
            "POST",
            { "content-type": "application/json" },
            { previous_chat_id: previousChatId }
          ).catch((error) => console.error("Failed to save chat memories", error));
        }

        try {
          const result = await apirequest( `chat_history?chat_id=${chat[0]}`, "GET", {
            "content-type": "application/json"
          });

          if (requestId !== navigationRequestRef.current) return;
          setChatId(chat[0]);
          setMessages(result.chat_history);

        } catch (error) {
          console.error("Error switching chat context:", error);
        }
      }} >
{/* chat title trsh buttons  */}
        <div className="flex items-center justify-between w-full">
          <span className="truncate max-w-[290px]">
            {chat[1]}
          </span>
          <button
          type="button"
          aria-label={`Delete ${chat[1]}`}
          className="opacity-0 group-hover:opacity-100 transition-opacity"
          onClick={(event) => {
            event.stopPropagation();
            setChatToDelete(chat[0]);
            setShowDeletePopup(true);     
          }}
        >
          <Trash2 size={16} />
        </button>
      </div>
    
      </div>

    ))
     }
    
    </div>
    )}
   </div>
    </div>
     {showDeletePopup && (
  <div className="delete-overlay">
    <div className="delete-popup">
      <h3>Delete Chat?</h3>
      <p>Are you sure you want to delete this chat?</p>

      <div className="delete-actions">
        <button onClick={() => setShowDeletePopup(false)}>
          Cancel
        </button>

        <button
          className="confirm-delete"
          onClick={async () => {
            await deleteChat(chatToDelete);
            setShowDeletePopup(false);
            setChatToDelete(null);
          }}
        >
          Delete
        </button>
      </div>
    </div>
  </div>
)}
        </>
    )
}

export default Sidebar;
