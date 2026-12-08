import { B_url } from "../config.js";

// Get Sign Up form values 
const signup = document.querySelector("#signup");
const signin = document.querySelector("#signin");
// Listen for Sign Up button click
signup.addEventListener("click", async () =>{
//geting the values of fields
const name1 = document.querySelector("#name1").value;
const name2 = document.querySelector("#name2").value;
const email = document.querySelector("#email").value;
const password1 = document.querySelector("#password1").value;
const password2 = document.querySelector("#password2").value;
const terms = document.querySelector("#terms").checked;

//validation 
if(name1 === "" || name2 === "" || email === "" || password1 === "" || password2 === "" || terms === false ){
    alert("please fill the all fields");
    return
}

if (password1 !== password2) {
    alert("Passwords do not match");
    return
}

const userdata = {  name:name1 + " " + name2, email:email, password:password1, }
try{ 
const response = await fetch(`${B_url}/auth/register`,
    {
    method:"POST",

    headers : {
    "content-type" : "application/json",
      }, 

    body :JSON.stringify(userdata),
    })

     const data = await response.json();

    alert(data.message || data.error);

    if (data.message) {
        window.location = "signin.html";
}
} catch (error) {
    console.error("Registration failed:", error);
    alert("Something went wrong. Please try again.");
}
})

signin.addEventListener("click", () => {
 window.location = "signin.html"

})

