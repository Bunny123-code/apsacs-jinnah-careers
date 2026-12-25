// Scroll to top
document.getElementById("back-to-top-btn").addEventListener("click", () => {
    window.scrollTo(0, 0);
});


function handleFormSubmission(form){
    form.addEventListener("submit", async (event) => {

        event.preventDefault()
        
        const submitBtn = form.querySelector('[type="submit"]');
        const originalText = submitBtn.textContent;
        submitBtn.disabled = true;
        submitBtn.classList.add("btn-loading");

        // Clear previous error messages
        let messageBoxes = form.querySelectorAll(".message-box");

        for (let box of messageBoxes){
            box.textContent = "";
            box.classList.remove("d-block");
        }


        const formData = new FormData(form);

        let data;

        try {
            const response = await fetch(form.action, {
                method: "POST",
                body: formData
            });

            data = await response.json();
        } catch(error){
            submitBtn.disabled = false;
            submitBtn.textContent = originalText;
            console.log("Submit Failed: ", error.message);
            alert("Some error occurred. Please Try again.");
            return;
        }

        if (data.redirect){
            window.location.href = data.redirect;
            return;
        }

        submitBtn.disabled = false;
        submitBtn.classList.remove("btn-loading");

        const errorDict = data.error;

        let messageBox = form.querySelector(`.${errorDict.category}-message-box`);

        messageBox.textContent = errorDict.message;
        messageBox.classList.add("d-block")
    });

}


function toggleDisplay(container1, triggerBtn, container2 = null) {

    triggerBtn.addEventListener("change", () => {

        if (triggerBtn.checked){
            container1.classList.add("d-none");
            if (container2) container2.classList.remove("d-none");
        }
        else{
            container1.classList.remove("d-none");
            if (container2) container2.classList.add("d-none");
        }

    });

}


function handleRadioDisplay(radioGroupName, containerClassName){

    radioButtons = document.querySelectorAll(`input[name="${radioGroupName}"`);

    radioButtons.forEach((radioBtn) => {

        if (radioBtn.checked){
            document.getElementById(radioBtn.dataset.targetContainer).classList.remove("d-none");
        }

        radioBtn.addEventListener("change", () => {

            document.querySelectorAll(`.${containerClassName}`).forEach((container) => {
                container.classList.add("d-none")
            });

            document.getElementById(radioBtn.dataset.targetContainer).classList.remove("d-none");
        });
    });

}


function addLoadingHelper(){

    document.addEventListener("submit", (event) => {
        const form = event.target;

        form.querySelector('button[type="submit"]').classList.add("btn-loading");
    });
}

