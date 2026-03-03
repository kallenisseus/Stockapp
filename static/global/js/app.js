// StockP\stockapp\static\global\js\app.js

// login
$(document).on('click', '.login-link', function() {
    $.get($(this).attr('href'), function(data) {
        $('body').append(data);
        $('#login-modal').show();
    });
    return false;
});

// search
<script src="{% static 'js/jquery.min.js' %}"></script>

// stock chart
