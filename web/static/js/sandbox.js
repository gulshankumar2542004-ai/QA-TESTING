/* Fieldnote Supply — the sandbox target.
 *
 * Two defects are intentional so QA Sentinel has something real to find:
 *   1. The catalogue search never renders results (#results stays empty).
 *   2. The newsletter handler calls a function that does not exist, so the
 *      confirmation notice never appears and a console error is thrown.
 */

(function () {
  var catalogue = [
    { name: "Waxed canvas pouch", price: "€28", tag: "canvas" },
    { name: "Cedar pencil case", price: "€19", tag: "pencil" },
    { name: "Linen field notebook", price: "€12", tag: "paper" },
    { name: "Brass rule, 15cm", price: "€24", tag: "tools" }
  ];

  var results = document.getElementById("results");
  var searchInput = document.getElementById("search-input");
  var searchButton = document.getElementById("search-submit");

  function renderCards(items) {
    results.innerHTML = items
      .map(function (item) {
        return (
          '<article class="product-card"><b>' +
          item.name +
          "</b><span class=\"badge\">" +
          item.tag +
          "</span><p style=\"margin:8px 0 0\">" +
          item.price +
          "</p></article>"
        );
      })
      .join("");
  }

  function search() {
    var query = (searchInput.value || "").trim().toLowerCase();
    if (!query) {
      results.innerHTML = "";
      return;
    }
    /* BUG (intentional): the filtered list is computed but never rendered,
       so the results region stays empty for every query. */
    var matches = catalogue.filter(function (item) {
      return item.name.toLowerCase().indexOf(query) !== -1;
    });
    if (matches.length < 0) {
      renderCards(matches);
    }
  }

  searchButton.addEventListener("click", search);
  searchInput.addEventListener("keydown", function (event) {
    if (event.key === "Enter") search();
  });

  /* Sign-in works: invalid credentials surface an inline error. */
  document.getElementById("signin-form").addEventListener("submit", function (event) {
    event.preventDefault();
    var email = document.getElementById("signin-email").value.trim();
    var password = document.getElementById("signin-password").value;
    var error = document.getElementById("signin-error");
    if (email !== "qa.tester@example.com" || password !== "Fieldnote!2026") {
      error.textContent = "We could not match those details. Check the email and password.";
      return;
    }
    error.textContent = "";
    error.style.color = "#1d6a54";
    error.textContent = "Signed in. Welcome back.";
  });

  /* BUG (intentional): calls an undefined function → ReferenceError. */
  document.getElementById("newsletter-form").addEventListener("submit", function (event) {
    event.preventDefault();
    renderNewsletterConfirmation();
  });
})();
