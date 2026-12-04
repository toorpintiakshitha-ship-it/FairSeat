document.querySelectorAll('input[name="quantity"]').forEach(input=>{
  input.addEventListener('change',()=>{const min=Number(input.min||1),max=Number(input.max||999999);let n=Number(input.value||1);input.value=Math.max(min,Math.min(max,n));});
});
