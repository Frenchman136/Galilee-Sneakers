/* "Are you sure?" before things that are hard to undo. */
(function () {
  document.addEventListener(
    "submit",
    function (e) {
      let f = e.target;
      let status = f.querySelector('select[name="new_status"]');
      if (
        status &&
        status.value === "cancelled" &&
        !confirm(
          "Cancel this order?\n\nIf it was confirmed, the pairs go back into stock and the customer is told.",
        )
      ) {
        e.preventDefault();
        return;
      }
      let action = f.querySelector('select[name="action"]');
      if (
        action &&
        action.value === "mark_cancelled" &&
        !confirm(
          "Cancel the selected orders? Stock for confirmed orders goes back on the shelf.",
        )
      )
        e.preventDefault();
    },
    true,
  );
})();
