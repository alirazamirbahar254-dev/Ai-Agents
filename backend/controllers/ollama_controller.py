# # for json data
# import json
# #for api request
# import urllib.request
# def ask_qwen(message):


#     payload = json.dumps(data).encode("utf-8")
#     request = urllib.request.Request(

#         "http://127.0.0.1:11434/api/generate",
#         data = payload,
#         headers={"Content-Type":"application/json"},
#         method="POST"

#     )

#     response = urllib.request.urlopen(request)
#     result = json.loads(response.read().decode("utf-8"))
#     return result["response"]

