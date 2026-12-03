import "./Sidebar.css";
import {B_url} from '../../config.js'
import apirequest from '../../services/api.js'
import {Bot, Search, PanelLeft, MessageSquarePlus, CalendarClock, History} from 'lucide-react';
import {useEffect, useRef, useState} from 'react'

function Sidebar({isOpen, onToggle, setMessages, setChatId}){

  const [Titles, setTitles] = useState([]);
  const [showTitles, setShowTitles] = useState(true);

  
    async function fetchTitles() {
      try {
        const response = await fetch(`${B_url}/chat_titles`, {
        });

        if (!response.ok) {
          throw new Error(`Failed to fetch chat titles: ${response.status}`);
        }

        const data = await response.json();
        setTitles(data.chat_titles);
        console.log("Fetched chat titles:", data.chat_titles);
      } catch (error) {
        console.error("Error fetching chat titles:", error);
      }
    }
useEffect(() => {
    fetchTitles();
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

    <button id="new_chat" onClick={async () => {
    try{ 
     const result = await fetch(`${B_url}/switch_chat`, {

             method: "POST",
             headers:{
                  "content-type": "application/json"
             },

          body: JSON.stringify({})

      })

      if (!result.ok) {
                throw new Error(`Chat request failed with status ${result.status}`)

            }else{
                  setChatId(null); // Reset chatId to null to start a new chat
                  setMessages([]); // Clear the messages for the new chat
                  await fetchTitles();

            }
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
