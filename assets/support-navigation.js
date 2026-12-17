/* Редстар — поведение общих компонентов */
(function () {
  'use strict';

  /* Keep the tariff heading below the sticky header. */
  document.addEventListener('click', function (event) {
    var link = event.target.closest('a[href="#price"]');
    if (!link || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    var heading = document.querySelector('.support-prices h2');
    if (!heading) return;
    event.preventDefault();
    var header = document.querySelector('.topbar');
    var offset = (header ? header.getBoundingClientRect().height : 0) + 16;
    if (location.hash !== '#price') history.pushState(null, '', '#price');
    window.scrollTo({
      top: window.scrollY + heading.getBoundingClientRect().top - offset,
      behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth'
    });
  }, true);

  var topButton = document.querySelector('.support-top');
  function updateTopButton() {
    topButton.hidden = window.scrollY <= window.innerHeight;
  }
  window.addEventListener('scroll', updateTopButton, {passive:true});
  updateTopButton();
  topButton.addEventListener('click', function () {
    window.scrollTo({top:0, behavior:window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth'});
  });
})();
