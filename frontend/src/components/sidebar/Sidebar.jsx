import "./Sidebar.css";
import apirequest from '../../services/api.js'
import { redirectToLogin } from "../../services/auth.js";
import {Bot, Search, PanelLeft, MessageSquarePlus, CalendarClock, History, LogOut} from 'lucide-react';
import {useEffect, useState} from 'react'

function Sidebar({isOpen, onToggle, setMessages, setChatId}){

  const [Titles, setTitles] = useState([]);
  const [showTitles, setShowTitles] = useState(true);

  
    async function fetchTitles() {
      const data = await apirequest("chat_titles");
      return data.chat_titles;
    }
useEffect(() => {
    let active = true;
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
    {!isOpen && (
      <div className="sidebar-collapse-control">
        <button
          id="toggle_sibar"
          aria-label="Open sidebar"
          aria-expanded={false}
          onClick={onToggle}
        >
          <PanelLeft size={18}/>
        </button>
      </div>
    )}
    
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
    {isOpen && (
      <button
        id="toggle_sibar"
        aria-label="Collapse sidebar"
        aria-expanded={true}
        onClick={onToggle}
      >
        <PanelLeft size={18}/>
      </button>
    )}
    </div>
   </div>
   <div>

    <button id="new_chat" onClick={async () => {
    try{ 
      await apirequest("switch_chat", "POST", { "content-type": "application/json" });
      setChatId(null);
      setMessages([]);
      setTitles(await fetchTitles());
          }catch (error) {
            console.error("Failed to switch chat context", error)
          }

    }}>

      <MessageSquarePlus size={18} />
      <span>New Chat</span>
    </button>

    <button id="scheduled">
      <CalendarClock size={18} />
      <span>Scheduled</span>
    </button>
  
    <button id="History" onClick={() => {
      setShowTitles(!showTitles);
    }}>
      <History size={18} />
      <span>History</span>
    </button>
    <button id="logout" onClick={redirectToLogin}>
      <LogOut size={18} />
      <span>Logout</span>
    </button>
    {showTitles && (
    <div className= "chat_titles relative top-5 max-h-[calc(100vh-200px)] overflow-y-auto scrollbar-thin scrollbar-thumb-gray-300 scrollbar-track-gray-100 -mr-2">
     {
      Titles.map((chat) => (
        
      <div key={chat[0]} className={`chat_title_item px-3 py-2 mb-2 rounded-lg text-sm font-medium cursor-pointer transition-colors hover:bg-[var(--accent-soft)] ${Titles[0] === chat ? "bg-[var(--accent-soft)]" : ""}`}onClick={async () => {
        try {
          
          const result = await apirequest( `chat_history?chat_id=${chat[0]}`, "GET", {
            "content-type": "application/json"
          });

          setChatId(chat[0]);
          setMessages(result.chat_history);

        } catch (error) {
          console.error("Error switching chat context:", error);
        }
      }} >
        <span>{chat[1]}</span>
    
      </div>

    ))
     }
    
    </div>
    )}
   </div>
    </div>
        </>
    )
}

export default Sidebar;
