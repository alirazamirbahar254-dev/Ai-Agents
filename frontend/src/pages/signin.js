import { B_url } from "../config.js";
import { getValidToken, redirectToDashboard, saveAuthSession } from "../services/auth.js";
const form = document.querySelector("form");
const signup = document.querySelector("#signup");

if (getValidToken()) redirectToDashboard();

signup.addEventListener("click", () =>{
window.location = "signup.html"

});

form.addEventListener("submit", async (event) =>{
event.preventDefault();

const email = document.querySelector("#email").value;
const password = document.querySelector("#password").value;
try {

const userdata = {email:email, password:password}
console.log("before fetch");
const response = await fetch(`${B_url}/auth/login`,{

method : "POST",
  credentials: "include",

headers : {
    "content-type" : "application/JSON",
},

body : JSON.stringify(userdata)
});
console.log(response.status);
const data = await response.json()
console.log("Login response:", data);

//redirect to task manager after login
if (!response.ok) {
  alert(data.detail || data.message || "Incorrect email or password");
  return;
}

if (!saveAuthSession(data[0])) {
  alert("Login did not return a valid token. Please try again.");
  return;
}

redirectToDashboard();
// console.log(data)

}

catch(error) {
   console.error("Login failed:", error);
   alert("Unable to reach the server. Please try again.");
}
})

// forgotpassword.addEventListener("click", () => {
// window.location = "forgot-password/forgot-password.html"
// })
