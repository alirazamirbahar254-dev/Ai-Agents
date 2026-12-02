import "./Sidebar.css";
import {B_url} from '../../config.js'
import {Bot, Search, PanelLeft, MessageSquarePlus, CalendarClock, History} from 'lucide-react';
import {useEffect, useRef, useState} from 'react'

function Sidebar({isOpen, onToggle, setMessages, setChatId}) {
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

    <div className="sidebar_btn ">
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
  
    <button id="History">
      <History size={18} />
      <span>History</span>
    </button>


   </div>
    </div>
        </>
    )
}

export default Sidebar;
