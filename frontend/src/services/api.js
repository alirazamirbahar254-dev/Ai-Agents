import { B_url } from "../config";
// API request function
async function apirequest(url, method = "GET", headers = {}, body = {}) {
const token = localStorage.getItem("token");
try{ 
    const result = await fetch(`${B_url}/${url}`,{

    method: method,
    headers: {
    ...headers,
    ...(token && { Authorization: `Bearer ${token}` })
},
    
    body: method == "GET" ? null : JSON.stringify(body)
  })
  
  if (!result.ok) {
    throw new Error(`API request failed with status ${result.status}`)
  }

  const data = await result.json()
  return data

}catch(error){
  console.error(`Error in API request to ${url}:`, error)
  throw error
}
}   

export default apirequest 
  